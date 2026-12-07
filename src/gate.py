"""Llama + Qwen agreement gate: a field is auto-accepted only if both runs accept the SAME label.

Writes data/outputs/labels_gate-<a>+<b>.jsonl in the same format as label.py, so evaluate/compare/conformal treat it as
another setup. votes = sum of both runs' verified votes when the top labels agree (0..8), else 0. The gate's components
(Llama 3.1 8B v3 + Qwen 2.5 7B v2) were fixed before any 2026/2023 data existed in the repo.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("phase", "therapeutic_purpose", "molecule_type", "cadro")
ABSTAIN = "ABSTAIN"


def combine(a: dict, b: dict) -> dict:
    """Gate two per-trial label records."""
    out = {"nct_id": a["nct_id"], "model": f"gate({a['model']}+{b['model']})", "prompt_version": "gate",
           "n_valid_samples": a["n_valid_samples"] + b["n_valid_samples"], "fields": {}}
    for f in FIELDS:
        fa, fb = a["fields"][f], b["fields"][f]
        agree_top = fa["top_label"] is not None and fa["top_label"] == fb["top_label"]
        accepted = fa["label"] != ABSTAIN and fa["label"] == fb["label"]
        out["fields"][f] = {
            "label": fa["label"] if accepted else ABSTAIN,
            "votes": fa["votes"] + fb["votes"] if agree_top else 0,
            "top_label": fa["top_label"] if agree_top else None,
            "evidence_quote": fa["evidence_quote"] if agree_top else None,
            "greedy_label": fa["greedy_label"],  # no-abstention baseline = first component's greedy label
            "greedy_verified": fa["greedy_verified"],
            "samples": fa["samples"] + fb["samples"],
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="llama3.1-8b_v3")
    ap.add_argument("--b", default="qwen2.5-7b_v2")
    args = ap.parse_args()
    A = {json.loads(l)["nct_id"]: json.loads(l) for l in open(ROOT / f"data/outputs/labels_{args.a}.jsonl")}
    B = {json.loads(l)["nct_id"]: json.loads(l) for l in open(ROOT / f"data/outputs/labels_{args.b}.jsonl")}
    ids = sorted(set(A) & set(B))
    out = ROOT / f"data/outputs/labels_gate-{args.a}+{args.b}_vgate.jsonl"
    with open(out, "w") as f:
        for n in ids:
            f.write(json.dumps(combine(A[n], B[n])) + "\n")
    print(f"wrote {out.name}: {len(ids)} trials")


if __name__ == "__main__":
    main()
