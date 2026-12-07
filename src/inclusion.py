"""Secondary task: approximate the report's trial-inclusion step from the registry snapshot.

The report (index date 2025-01-01) includes Phase 1, 1/2, 2, 2/3 and 3 drug trials that were active on the index date
(recruiting, active not recruiting, enrolling by invitation, not yet recruiting) and excludes non-pharmacologic
interventions, supplements, medical foods and stem cells. Our snapshot is later than the index date, so the status AT
the index date is unknown. We approximate it with dates:
  registered (first submitted) <= index, and primary completion >= index, and not WITHDRAWN;
  interventional; phase in {PHASE1, PHASE2, PHASE3} (EARLY_PHASE1 = Phase 0 excluded);
  at least one DRUG or BIOLOGICAL intervention.
Reports precision/recall of this rule against the 182 gold trials. Not used by the labelling evaluation.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INDEX = "2025-01-01"


def _date(d: dict | None) -> str:
    s = (d or {}).get("date", "")
    return s + "-01" if len(s) == 7 else s  # month-precision dates -> first of month


def candidate(st: dict) -> bool:
    """True if a study passes the approximate inclusion rule."""
    ps = st["protocolSection"]
    design, status = ps.get("designModule", {}), ps.get("statusModule", {})
    if design.get("studyType") != "INTERVENTIONAL":
        return False
    if not set(design.get("phases", [])) & {"PHASE1", "PHASE2", "PHASE3"}:
        return False
    types = {i.get("type") for i in ps.get("armsInterventionsModule", {}).get("interventions", [])}
    if not types & {"DRUG", "BIOLOGICAL"}:
        return False
    if status.get("overallStatus") == "WITHDRAWN":
        return False
    first = status.get("studyFirstSubmitDate", "9999")
    pcd = _date(status.get("primaryCompletionDateStruct"))
    return first <= INDEX and pcd >= INDEX


def miss_reason(st: dict) -> str:
    """Which rule a gold trial fails (first failing rule, in a fixed order)."""
    ps = st["protocolSection"]
    status, design = ps.get("statusModule", {}), ps.get("designModule", {})
    types = {i.get("type") for i in ps.get("armsInterventionsModule", {}).get("interventions", [])}
    if status.get("overallStatus") == "WITHDRAWN":
        return "withdrawn in snapshot"
    if not set(design.get("phases", [])) & {"PHASE1", "PHASE2", "PHASE3"}:
        return "phase " + "/".join(design.get("phases", [])) + " in registry"
    if not types & {"DRUG", "BIOLOGICAL"}:
        return "no DRUG/BIOLOGICAL intervention type"
    if _date(status.get("primaryCompletionDateStruct")) < INDEX:
        return "primary completion date before index in snapshot (status now " + status.get("overallStatus", "") + ")"
    if status.get("studyFirstSubmitDate", "9999") > INDEX:
        return "registered after index"
    return "not returned by condition query"


def main() -> None:
    snap = (ROOT / "data/raw/SNAPSHOT").read_text().strip()
    path = ROOT / "data/raw" / snap / "studies_cond.jsonl"
    gold = set(pd.read_csv(ROOT / "data/gold/gold_2025.csv").nct_id)
    cands = set()
    for line in open(path):
        st = json.loads(line)
        if candidate(st):
            cands.add(st["protocolSection"]["identificationModule"]["nctId"])
    tp = len(cands & gold)
    reasons: dict[str, int] = {}
    for line in open(ROOT / "data/raw" / snap / "studies_gold.jsonl"):
        st = json.loads(line)
        nct = st["protocolSection"]["identificationModule"]["nctId"]
        if nct in cands or nct not in gold:  # the snapshot also holds other report years' trials
            continue
        r = miss_reason(st)
        reasons[r] = reasons.get(r, 0) + 1
    out = {"index_date": INDEX, "snapshot": snap, "n_candidates": len(cands), "n_gold": len(gold),
           "overlap": tp, "precision": tp / len(cands), "recall": tp / len(gold),
           "gold_missed_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
           "gold_missed": sorted(gold - cands)[:200],
           "note": "Approximation from dates in a later snapshot; status on the index date is not observable."}
    (ROOT / "results").mkdir(exist_ok=True)
    json.dump(out, open(ROOT / "results/inclusion.json", "w"), indent=1)
    print({k: v for k, v in out.items() if k != "gold_missed"})


if __name__ == "__main__":
    main()
