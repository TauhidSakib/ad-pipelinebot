"""ChEMBL mechanism lookup for each trial's investigational agents.

Drug names come ONLY from the trial record's intervention names / other names (never from the gold
tables). Each name is matched to ChEMBL by exact synonym or exact preferred name (case-insensitive);
salt forms are mapped to their parent molecule; then the parent's mechanisms and target names are fetched.
Every API response is cached in data/raw/chembl/ so later runs are offline and reproducible.

Output: data/raw/chembl/mechanisms.json  {nct_id: {"text": <ChEMBL section text>, "molecules": [...]}}
The text is what prompt v4 shows the model as SECTION C, and what verify checks quotes against.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from label import load_snapshot  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
API = "https://www.ebi.ac.uk/chembl/api/data"
CACHE = ROOT / "data/raw/chembl"
HEADERS = {"User-Agent": "ad-pipelinebot/0.1 (research prototype)"}
SKIP = re.compile(r"placebo|saline|vehicle|sham|standard of care|usual care|matching", re.I)
DOSE = re.compile(r"\b\d+(\.\d+)?\s*(mg|mcg|µg|g|ml|iu|units?|%)\b.*$", re.I)


def _get(path: str, params: dict) -> dict:
    """Cached GET against the ChEMBL REST API."""
    key = hashlib.sha256(json.dumps([path, params], sort_keys=True).encode()).hexdigest()[:24]
    f = CACHE / "api" / f"{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    for attempt in range(4):
        try:
            r = requests.get(f"{API}/{path}.json", params=params, headers=HEADERS, timeout=60)
            if r.status_code == 200:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(r.text)
                return r.json()
        except requests.RequestException:
            pass
        time.sleep(2 ** attempt)
    return {}


def candidate_names(study: dict) -> list[str]:
    """Investigational agent names from the record (intervention names + other names), cleaned."""
    names: list[str] = []
    for iv in study["protocolSection"].get("armsInterventionsModule", {}).get("interventions", []):
        if iv.get("type") not in ("DRUG", "BIOLOGICAL", "COMBINATION_PRODUCT", "GENETIC"):
            continue
        for raw in [iv.get("name", "")] + iv.get("otherNames", []):
            if not raw or SKIP.search(raw):
                continue
            for part in re.split(r"\s*(?:\+|/|,| and | plus | with )\s*", raw):
                part = DOSE.sub("", re.sub(r"\(.*?\)", "", part)).strip(" -.;:")
                if 2 < len(part) <= 60 and part.lower() not in (n.lower() for n in names):
                    names.append(part)
    return names


def match_molecule(name: str) -> dict | None:
    """Exact (case-insensitive) synonym or preferred-name match; returns the parent molecule record."""
    hits = _get("molecule", {"molecule_synonyms__molecule_synonym__iexact": name, "limit": 5}).get("molecules", [])
    if not hits:
        hits = _get("molecule", {"pref_name__iexact": name, "limit": 5}).get("molecules", [])
    if not hits:
        return None
    m = hits[0]
    parent = (m.get("molecule_hierarchy") or {}).get("parent_chembl_id")
    if parent and parent != m["molecule_chembl_id"]:
        pm = _get(f"molecule/{parent}", {})
        if pm:
            m = pm
    return m


def mechanisms(chembl_id: str) -> list[dict]:
    """Mechanism records for a molecule, each with its target's preferred name."""
    out = []
    for mech in _get("mechanism", {"molecule_chembl_id": chembl_id, "limit": 20}).get("mechanisms", []):
        tgt = mech.get("target_chembl_id")
        tname = _get(f"target/{tgt}", {}).get("pref_name") if tgt else None
        out.append({"mechanism_of_action": mech.get("mechanism_of_action"), "action_type": mech.get("action_type"),
                    "target_chembl_id": tgt, "target_name": tname})
    return out


def section_text(found: list[dict]) -> str:
    """Render ChEMBL findings as the model-facing SECTION C text (one line per mechanism)."""
    lines = []
    for f in found:
        head = f"ChEMBL {f['chembl_id']} {f['pref_name']} (matched record name '{f['query']}'; type {f['molecule_type']})"
        if not f["mechanisms"]:
            lines.append(f"{head}: no mechanism annotated in ChEMBL")
        for m in f["mechanisms"]:
            lines.append(f"{head}: mechanism of action: {m['mechanism_of_action']}; action type: {m['action_type']}; "
                         f"target: {m['target_name']}")
    return "\n".join(lines) if lines else "No ChEMBL match for the record's intervention names."


def main() -> None:
    studies = load_snapshot()

    def one(nct: str) -> tuple[str, dict]:
        found, seen = [], set()
        for name in candidate_names(studies[nct]):
            m = match_molecule(name)
            if not m or m["molecule_chembl_id"] in seen:
                continue
            seen.add(m["molecule_chembl_id"])
            found.append({"query": name, "chembl_id": m["molecule_chembl_id"], "pref_name": m.get("pref_name"),
                          "molecule_type": m.get("molecule_type"), "mechanisms": mechanisms(m["molecule_chembl_id"])})
        return nct, {"names_tried": candidate_names(studies[nct]), "molecules": found, "text": section_text(found)}

    out: dict[str, dict] = {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:  # modest concurrency; every response is cached
        for i, (nct, rec) in enumerate(ex.map(one, sorted(studies)), 1):
            out[nct] = rec
            if i % 25 == 0:
                print(f"  {i}/{len(studies)} trials", flush=True)
    n_match = sum(bool(v["molecules"]) for v in out.values())
    CACHE.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(CACHE / "mechanisms.json", "w"), indent=1)
    with_mech = sum(any(f["mechanisms"] for f in v["molecules"]) for v in out.values())
    print(f"{len(out)} trials; ChEMBL molecule match: {n_match}; with >=1 annotated mechanism: {with_mech}")


if __name__ == "__main__":
    main()
