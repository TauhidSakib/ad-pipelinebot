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
from verify import record_text, verify_quote  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ABSTAIN = "ABSTAIN"

SYSTEM = (
    "You are an expert curator of Alzheimer's disease clinical trials. You label one "
    "ClinicalTrials.gov record using fixed category definitions. Base every label only on the "
    "record text. For each field, copy an evidence_quote VERBATIM from the record (a short "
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


def build_prompt(text: str, schema: dict[str, Field], prompt_version: int = 2) -> str:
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
    parts.append("TRIAL RECORD:\n<<<\n" + text + "\n>>>\n")
    parts.append('Return JSON: {"phase": {"evidence_quote": ..., "label": ..., "confidence": 0-1}, '
                 '"therapeutic_purpose": {...}, "molecule_type": {...}, "cadro": {...}}')
    return "\n".join(parts)


def json_schema(schema: dict[str, Field]) -> dict:
    """Ollama structured-output schema: label constrained to the allowed enum."""
    def field(f: Field) -> dict:
        # evidence_quote first: constrained decoding follows property order, so the model
        # commits to evidence before choosing the label.
        return {"type": "object", "properties": {
            "evidence_quote": {"type": "string"},
            "label": {"type": "string", "enum": list(f.labels)},
            "confidence": {"type": "number"}},
            "required": ["evidence_quote", "label", "confidence"]}
    return {"type": "object", "properties": {n: field(schema[n]) for n in FIELDS}, "required": list(FIELDS)}


class LLM:
    """Minimal cached Ollama chat client."""

    def __init__(self, cfg: dict, schema: dict[str, Field]):
        self.model, self.url = cfg["model"], cfg["ollama_url"]
        self.cache = ROOT / cfg["paths"]["cache"]
        self.cache.mkdir(parents=True, exist_ok=True)
        self.fmt = json_schema(schema)
        self.num_ctx = cfg["sampling"]["num_ctx"]
        self.calls = self.hits = self.timeouts = 0

    def __call__(self, prompt: str, temperature: float, seed: int) -> str:
        opts = {"temperature": temperature, "seed": seed, "num_ctx": self.num_ctx}
        key = hashlib.sha256(json.dumps([self.model, SYSTEM, prompt, opts, self.fmt], sort_keys=True).encode()).hexdigest()
        path = self.cache / f"{key}.json"
        if path.exists():
            self.hits += 1
            return json.loads(path.read_text())["content"]
        try:
            r = requests.post(f"{self.url}/api/chat", timeout=300, json={
                "model": self.model, "stream": False, "format": self.fmt, "options": opts,
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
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
    return out


def label_trial(study: dict, llm: LLM, schema: dict[str, Field], cfg: dict) -> dict:
    """Draw 4 samples for one trial and aggregate per field with abstention."""
    s = cfg["sampling"]
    text = record_text(study)
    prompt = build_prompt(text, schema, cfg.get("prompt_version", 1))
    plan = [(s["temperature_greedy"], cfg["seed"])] + [(s["temperature_hot"], cfg["seed"] + 1 + i) for i in range(s["n_hot"])]
    samples = []
    for temp, seed in plan:
        parsed = None
        for retry in range(s["max_retries"] + 1):
            parsed = parse_sample(llm(prompt, temp, seed + 1000 * retry), schema)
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
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    schema = load_schema(ROOT / cfg["paths"]["schema"])
    ids = sorted(pd.read_csv(ROOT / cfg["paths"]["gold"], usecols=["nct_id"]).nct_id)  # IDs only
    ids = ids[: args.limit] if args.limit else ids
    studies = load_snapshot()
    llm = LLM(cfg, schema)
    out = ROOT / cfg["paths"]["labels"]
    results: dict[str, dict] = {}
    # Trials are independent; with OLLAMA_NUM_PARALLEL>1 the server batches concurrent requests.
    # Results are identical to a sequential run (fixed seeds, per-call cache); output is sorted by NCT ID.
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(label_trial, studies[n], llm, schema, cfg): n for n in ids}
        for i, fut in enumerate(cf.as_completed(futs), 1):
            r = fut.result()
            r["model"] = cfg["model"]
            results[r["nct_id"]] = r
            summ = " ".join(f"{k}={v['label']}" for k, v in r["fields"].items())
            print(f"[{i}/{len(ids)}] {r['nct_id']} {summ} (calls={llm.calls} cache_hits={llm.hits} timeouts={llm.timeouts})", flush=True)
    with open(out, "w") as f:
        for n in ids:
            f.write(json.dumps(results[n]) + "\n")

if __name__ == "__main__":
    main()
