"""Label trials with a local LLM (Ollama): evidence quotes + self-consistency abstention.

For each trial we draw 4 samples (1 greedy at T=0, 3 at T=0.7; fixed seeds). Each sample returns,
for every field, {label, evidence_quote, confidence}. A sample's vote counts only if its label is
in the schema AND its evidence quote verifies against the record (verify.py). A field is accepted
when >= min_agree of the 4 samples vote for the same label; otherwise it is ABSTAIN (human review).

Leakage rule: this module reads only the NCT IDs from the gold file (to know which trials to
label). It never sees, and never sends to the model, any gold label or report text.
Every LLM call is cached on disk by sha256(model + prompt + options).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema import FIELDS, Field, load_schema, normalise_label  # noqa: E402
from verify import (record_text, record_text_v3, record_text_v4, verify_quote,  # noqa: E402
                    verify_quote_in_a_or_c, verify_quote_in_section_a)

ROOT = Path(__file__).resolve().parents[1]
ABSTAIN = "ABSTAIN"

SYSTEM = (
    "You are an expert curator of Alzheimer's disease clinical trials. You label one "
    "ClinicalTrials.gov record using fixed category definitions. Base every label only on the "
    "record text. For each field, copy an evidence_quote VERBATIM from the record (a short "
    "contiguous span, 3-30 words, exact characters) that best supports the label. Output JSON only."
)


SYSTEM_V3 = (
    "You are an expert curator of Alzheimer's disease clinical trials. You label one "
    "ClinicalTrials.gov record using fixed category definitions, using the record and your knowledge of the "
    "named investigational agent. For each field, copy an evidence_quote VERBATIM from the record (a short "
    "contiguous span, 3-30 words, exact characters) that best supports the label. Output JSON only."
)


# Prompt v2 (added after the v1 evaluation, see README "Prompt revision"): v1 showed the bare label
# "DTT" without expansion and the model labelled most DTT trials "Cognitive enhancement". v2 glosses each
# purpose label with the report's own definition. No CADRO/phase/molecule wording changed.
PURPOSE_GLOSS_V2 = (
    'Label meanings: "DTT" = disease-targeted therapy: the agent is intended to change a specific aspect of '
    "AD pathophysiology with the intention of slowing clinical decline. \"Cognitive enhancement\" = symptomatic "
    "therapy intended to improve cognitive symptoms present at baseline. \"Neuropsychiatric symptom treatment\" = "
    "symptomatic therapy intended to reduce neuropsychiatric symptoms (e.g., agitation, psychosis, apathy, depression). "
    "Both DTT and symptomatic trials usually measure cognition; decide by the agent's intended mechanism, not by the outcome scale."
)


# Prompt v3 (frozen before the 2024 held-out evaluation): the record is split into Section A (agent) and
# Section B (eligibility/outcomes). Mechanism-type fields must quote Section A; this targets the main v2 error
# (eligibility biomarkers quoted as the drug's target). The model may use its own knowledge of the named agent,
# as human curators do, but the quote must still come from Section A.
SECTION_FIELDS = ("therapeutic_purpose", "molecule_type", "cadro")
V3_RULES = (
    "EVIDENCE RULES: For therapeutic_purpose, molecule_type and cadro, the evidence_quote must be copied from "
    "SECTION A and must describe the investigational agent (its name, mechanism, target or nature). Quotes from "
    "SECTION B are rejected: eligibility biomarkers (e.g. amyloid positivity) and outcome scales describe the "
    "participants and measurements, not the drug. The evidence_quote must be copied character-for-character from "
    "the record; never paraphrase or add words. You may use your knowledge of the named agent's mechanism to choose "
    "the label: put that knowledge in 'rationale' (max 25 words), not in the quote. For phase, quote the Phase line.\n"
)


# Prompt v4 (designed on 2025 only, frozen before the held-out run): v3 + SECTION C, the trial's ChEMBL mechanism
# record (src/mechanism.py). Mechanism-field quotes may come from SECTION A or SECTION C.
V4_RULES = (
    "EVIDENCE RULES: For therapeutic_purpose, molecule_type and cadro, the evidence_quote must be copied from "
    "SECTION A or SECTION C and must describe the investigational agent (its name, mechanism, target or nature). "
    "SECTION C is the drug's curated ChEMBL mechanism record; when it is present, prefer it as evidence for cadro "
    "and molecule_type and map its mechanism/target to the closest CADRO category. Quotes from SECTION B are "
    "rejected: eligibility biomarkers (e.g. amyloid positivity) and outcome scales describe the participants, not "
    "the drug. The evidence_quote must be copied character-for-character; never paraphrase. Put any reasoning or "
    "knowledge in 'rationale' (max 25 words). For phase, quote the Phase line.\n"
)
# Prompt v5 (added 2026-12-07, AFTER the 2026 results of v2-v4 were seen; not frozen with prompts-frozen):
# v4 + SECTION D, labelled agents from earlier pipeline reports retrieved by mechanism-text similarity
# (src/hybrid.py; only report years before the test year), + an amyloid rule. Evidence rules are unchanged:
# quotes must come from SECTION A or C, never from SECTION D.
V5_RULES = (
    "SECTION D lists agents labelled by the experts in EARLIER annual pipeline reports whose mechanism text is "
    "most similar to this trial's agent. Use them as calibration for how the experts map mechanisms to cadro, "
    "therapeutic_purpose and molecule_type. Never quote SECTION D. "
    "AMYLOID RULE: choose cadro 'Amyloid beta' only if SECTION A or SECTION C states that the agent targets amyloid "
    "(e.g. amyloid, A-beta, BACE/secretase for amyloid production); amyloid-positive participants or amyloid PET "
    "outcomes are not evidence of an amyloid-targeting drug.\n"
)
SECTION_D = "### SECTION D - LABELLED EXAMPLES FROM EARLIER REPORTS (calibration only; never quote)"
_CHEMBL: dict | None = None


def chembl_text(nct: str) -> str:
    """ChEMBL SECTION C text for a trial (data/raw/chembl/mechanisms.json, built by mechanism.py)."""
    global _CHEMBL
    if _CHEMBL is None:
        _CHEMBL = json.loads((ROOT / "data/raw/chembl/mechanisms.json").read_text())
    return _CHEMBL.get(nct, {}).get("text", "No ChEMBL match for the record's intervention names.")


def build_prompt(text: str, schema: dict[str, Field], prompt_version: int = 2, examples: str = "") -> str:
    """Prompt = field definitions + allowed labels + the record. Contains no gold information."""
    parts = ["FIELDS TO LABEL (choose exactly one allowed label per field):\n"]
    hints = {
        "phase": "If the record spans two phases, use the higher one.",
        "molecule_type": "Classify the investigational agent itself as biologic or small molecule, whatever its purpose.",
        "cadro": "The target process (CADRO category) of the investigational agent.",
        "therapeutic_purpose": PURPOSE_GLOSS_V2 if prompt_version >= 2 else "",
    }
    for name in FIELDS:
        f = schema[name]
        parts.append(f"## {name}\nAllowed labels: {json.dumps(list(f.labels))}\nDefinition: {f.definition}\n{hints[name]}\n")
    if prompt_version >= 4:
        parts.append(V4_RULES)
        if prompt_version >= 5:
            parts.append(V5_RULES)
    elif prompt_version >= 3:
        parts.append(V3_RULES)
    parts.append("TRIAL RECORD:\n<<<\n" + text + "\n>>>\n")
    if prompt_version >= 5:
        parts.append(SECTION_D + "\n" + examples + "\n")
    if prompt_version >= 3:
        parts.append('Return JSON: {"phase": {"evidence_quote": ..., "rationale": ..., "label": ..., "confidence": 0-1}, '
                     '"therapeutic_purpose": {...}, "molecule_type": {...}, "cadro": {...}}')
    else:
        parts.append('Return JSON: {"phase": {"evidence_quote": ..., "label": ..., "confidence": 0-1}, '
                     '"therapeutic_purpose": {...}, "molecule_type": {...}, "cadro": {...}}')
    return "\n".join(parts)


def json_schema(schema: dict[str, Field], prompt_version: int = 2) -> dict:
    """Ollama structured-output schema: label constrained to the allowed enum.

    v3 adds a short unverified 'rationale' (where the model may use its knowledge of the agent) so that
    'evidence_quote' stays a verbatim copy; on 10 development trials v3 without it paraphrased knowledge as quotes.
    """
    def field(f: Field) -> dict:
        # evidence_quote first: constrained decoding follows property order, so the model
        # commits to evidence before choosing the label.
        props = {"evidence_quote": {"type": "string"}}
        if prompt_version >= 3:
            props["rationale"] = {"type": "string"}
        props["label"] = {"type": "string", "enum": list(f.labels)}
        props["confidence"] = {"type": "number"}
        return {"type": "object", "properties": props, "required": list(props)}
    return {"type": "object", "properties": {n: field(schema[n]) for n in FIELDS}, "required": list(FIELDS)}


class LLM:
    """Minimal cached Ollama chat client."""

    def __init__(self, cfg: dict, schema: dict[str, Field]):
        self.model, self.url = cfg["model"], cfg["ollama_url"]
        self.cache = ROOT / cfg["paths"]["cache"]
        self.cache.mkdir(parents=True, exist_ok=True)
        self.fmt = json_schema(schema, cfg.get("prompt_version", 2))
        self.num_ctx = cfg["sampling"]["num_ctx"]
        self.calls = self.hits = self.timeouts = 0

    def __call__(self, prompt: str, temperature: float, seed: int, system: str = SYSTEM) -> str:
        opts = {"temperature": temperature, "seed": seed, "num_ctx": self.num_ctx}
        key = hashlib.sha256(json.dumps([self.model, system, prompt, opts, self.fmt], sort_keys=True).encode()).hexdigest()
        path = self.cache / f"{key}.json"
        if path.exists():
            self.hits += 1
            return json.loads(path.read_text())["content"]
        try:
            r = requests.post(f"{self.url}/api/chat", timeout=300, json={
                "model": self.model, "stream": False, "format": self.fmt, "options": opts,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
            r.raise_for_status()
        except requests.exceptions.Timeout:
            # Runaway generation: treat as an invalid sample (caller retries with another seed). Not cached.
            self.timeouts += 1
            return ""
        content = r.json()["message"]["content"]
        path.write_text(json.dumps({"model": self.model, "options": opts, "content": content}))
        self.calls += 1
        return content


def parse_sample(raw: str, schema: dict[str, Field]) -> dict | None:
    """Parse/validate one model output; None if it is not valid JSON with all fields."""
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return None
    out = {}
    for name in FIELDS:
        v = obj.get(name)
        if not isinstance(v, dict):
            return None
        lab = normalise_label(schema[name], v.get("label", ""))
        out[name] = {"label": lab, "evidence_quote": v.get("evidence_quote"), "confidence": v.get("confidence")}
        if "rationale" in v:
            out[name]["rationale"] = v.get("rationale")
    return out


def label_trial(study: dict, llm: LLM, schema: dict[str, Field], cfg: dict) -> dict:
    """Draw 4 samples for one trial and aggregate per field with abstention."""
    s = cfg["sampling"]
    pv = cfg.get("prompt_version", 1)
    nct = study["protocolSection"]["identificationModule"]["nctId"]
    ctext = chembl_text(nct) if pv >= 4 else ""
    text = record_text_v4(study, ctext) if pv >= 4 else record_text_v3(study) if pv >= 3 else record_text(study)
    prompt = build_prompt(text, schema, pv, cfg.get("examples", {}).get(nct, ""))
    plan = [(s["temperature_greedy"], cfg["seed"])] + [(s["temperature_hot"], cfg["seed"] + 1 + i) for i in range(s["n_hot"])]
    samples = []
    for temp, seed in plan:
        parsed = None
        for retry in range(s["max_retries"] + 1):
            parsed = parse_sample(llm(prompt, temp, seed + 1000 * retry, SYSTEM_V3 if pv >= 3 else SYSTEM), schema)
            if parsed:
                break
        samples.append(parsed)
    nct = study["protocolSection"]["identificationModule"]["nctId"]
    res = {"nct_id": nct, "n_valid_samples": sum(x is not None for x in samples), "fields": {}}
    for name in FIELDS:
        per = []
        for x in samples:
            if x is None:
                per.append({"label": None, "evidence_quote": None, "verified": False})
                continue
            d = dict(x[name])
            if pv >= 4 and name in SECTION_FIELDS:
                d["verified"] = d["label"] is not None and verify_quote_in_a_or_c(d["evidence_quote"], study, ctext)
            elif pv >= 3 and name in SECTION_FIELDS:
                d["verified"] = d["label"] is not None and verify_quote_in_section_a(d["evidence_quote"], study)
            else:
                d["verified"] = d["label"] is not None and verify_quote(d["evidence_quote"], text)
            per.append(d)
        votes = Counter(d["label"] for d in per if d["verified"])
        top, n = votes.most_common(1)[0] if votes else (None, 0)
        final = top if n >= s["min_agree"] else ABSTAIN
        greedy = per[0]["label"]  # baseline: same LLM, no abstention, no verification
        ev = next((d["evidence_quote"] for d in per if d["verified"] and d["label"] == top), None)
        res["fields"][name] = {"label": final, "votes": n, "top_label": top, "evidence_quote": ev,
                               "greedy_label": greedy, "greedy_verified": per[0]["verified"],
                               "samples": per}
    return res


def run_name(model: str, prompt_version: int) -> str:
    """File-safe run id, e.g. 'llama3.1-8b_v3'."""
    return f"{model.replace(':', '-')}_v{prompt_version}"


def load_snapshot() -> dict[str, dict]:
    """Load gold-trial records from the snapshot named in data/raw/SNAPSHOT."""
    snap = (ROOT / "data/raw/SNAPSHOT").read_text().strip()
    studies = {}
    for line in open(ROOT / "data/raw" / snap / "studies_gold.jsonl"):
        st = json.loads(line)
        studies[st["protocolSection"]["identificationModule"]["nctId"]] = st
    return studies


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="label only the first N gold trials")
    ap.add_argument("--workers", type=int, default=4, help="concurrent trials (match OLLAMA_NUM_PARALLEL)")
    ap.add_argument("--model", default=None, help="override config model")
    ap.add_argument("--prompt-version", type=int, default=None, help="override config prompt_version")
    ap.add_argument("--years", default="2025", help="comma-separated gold years whose trial IDs to label")
    ap.add_argument("--out", default=None, help="output jsonl (default: labels_<model>_v<pv>.jsonl)")
    ap.add_argument("--ids-file", default=None, help="label exactly these NCT IDs (one per line)")
    ap.add_argument("--test-year", type=int, default=None, help="v5: retrieve examples only from reports before this year")
    ap.add_argument("--exclude-year", type=int, default=None, help="skip trials listed in this year's gold (e.g. 2025 dev)")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    if args.model:
        cfg["model"] = args.model
    if args.prompt_version:
        cfg["prompt_version"] = args.prompt_version
    schema = load_schema(ROOT / cfg["paths"]["schema"])
    ids = sorted({n for y in args.years.split(",")  # IDs only, never labels
                  for n in pd.read_csv(ROOT / f"data/gold/gold_{y}.csv", usecols=["nct_id"]).nct_id})
    if args.exclude_year:
        ids = sorted(set(ids) - set(pd.read_csv(ROOT / f"data/gold/gold_{args.exclude_year}.csv", usecols=["nct_id"]).nct_id))
    if args.ids_file:
        ids = sorted(l.strip() for l in open(args.ids_file) if l.strip())
    ids = ids[: args.limit] if args.limit else ids
    print(f"MODEL={cfg['model']} PROMPT_VERSION={cfg['prompt_version']} N_TRIALS={len(ids)}", flush=True)
    studies = load_snapshot()
    if cfg["prompt_version"] >= 5:
        if not args.test_year:
            raise SystemExit("prompt v5 needs --test-year (examples come only from earlier reports)")
        from hybrid import Retriever, drug_description
        chem = json.loads((ROOT / "data/raw/chembl/mechanisms.json").read_text())
        ret = Retriever(list(range(2023, args.test_year)))
        cfg["examples"] = {n: ret.examples(drug_description(studies[n], chem)) for n in ids}
    llm = LLM(cfg, schema)
    out = Path(args.out) if args.out else ROOT / "data/outputs" / f"labels_{run_name(cfg['model'], cfg['prompt_version'])}.jsonl"
    results: dict[str, dict] = {}
    # Trials are independent; with OLLAMA_NUM_PARALLEL>1 the server batches concurrent requests.
    # Results are identical to a sequential run (fixed seeds, per-call cache); output is sorted by NCT ID.
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(label_trial, studies[n], llm, schema, cfg): n for n in ids}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            r = fut.result()
            r["model"] = cfg["model"]
            r["prompt_version"] = cfg["prompt_version"]
            if cfg.get("examples"):
                # the retrieved examples quote report tables (CC BY-NC-ND); they are rebuilt from the local gold
                # files at run time and not stored with the labels
                r["test_year"] = args.test_year
            results[r["nct_id"]] = r
            summ = " ".join(f"{k}={v['label']}" for k, v in r["fields"].items())
            print(f"[{i}/{len(ids)}] {r['nct_id']} {summ} (calls={llm.calls} cache_hits={llm.hits} timeouts={llm.timeouts})", flush=True)
    with open(out, "w") as f:
        for n in ids:
            f.write(json.dumps(results[n]) + "\n")

if __name__ == "__main__":
    main()
