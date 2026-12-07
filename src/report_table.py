"""Print the README metrics tables from results/metrics.json (and results/v1_prompt/metrics.json).

Keeps every number in the README traceable to metrics.json: the README tables are pasted from this output.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"phase": "Phase", "therapeutic_purpose": "Therapeutic purpose",
         "molecule_type": "Biologic vs small molecule", "cadro": "CADRO category"}


def pct(x: float | None) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def main() -> None:
    m = json.load(open(ROOT / "results/metrics.json"))
    m = m.get("primary", m)
    print("| Field | n | Coverage | Agreement on accepted | Agreement, all (abstain = wrong) | LLM, no abstention | Keyword rules | Majority class |")
    print("|---|---|---|---|---|---|---|---|")
    for f, v in m["fields"].items():
        print(f"| {NAMES[f]} | {v['n_evaluable']} | {pct(v['coverage'])} | {pct(v['accuracy_on_accepted'])} | "
              f"{pct(v['accuracy_all_abstain_wrong'])} | {pct(v['baseline_llm_no_abstention_accuracy'])} | "
              f"{pct(v.get('baseline_rule_accuracy'))} | {pct(v['baseline_majority_accuracy'])} |")
    c = m["fields"]["cadro"]
    print(f"\nCADRO macro-F1: abstaining model {c['macro_f1_accepted_abstain_wrong']:.2f}; "
          f"LLM no abstention {c['macro_f1_llm_no_abstention']:.2f}; keyword rules {c['macro_f1_rule']:.2f}")
    print("\n" + m["headline_pooled"] + "\n" + m["headline_cadro"])
    v1p = ROOT / "results/v1_prompt/metrics.json"
    if v1p.exists():
        v1 = json.load(open(v1p))
        print("\n| Field | v1 coverage | v1 agreement on accepted | v2 coverage | v2 agreement on accepted |")
        print("|---|---|---|---|---|")
        for f in m["fields"]:
            a, b = v1["fields"][f], m["fields"][f]
            print(f"| {NAMES[f]} | {pct(a['coverage'])} | {pct(a['accuracy_on_accepted'])} | "
                  f"{pct(b['coverage'])} | {pct(b['accuracy_on_accepted'])} |")
        print(f"| Pooled | {pct(v1['pooled']['coverage'])} | {pct(v1['pooled']['accuracy_on_accepted'])} | "
              f"{pct(m['pooled']['coverage'])} | {pct(m['pooled']['accuracy_on_accepted'])} |")


if __name__ == "__main__":
    main()
