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


if __name__ == "__main__" and len(__import__("sys").argv) == 1:
    main()


HYB = [("carry_over", "Carry-over only"), ("qwen2.5-7b_v2", "Qwen v2 alone"),
       ("carry_over+qwen_v2", "**Carry-over + Qwen v2**"), ("hybrid_v5", "**Carry-over + Qwen v5 (few-shot)**"),
       ("hybrid_v5+amyloid_rule", "Carry-over + v5 + amyloid rule")]


def ci(c) -> str:
    return "" if not c else f" [{100 * c[0]:.0f}–{100 * c[1]:.0f}]"


def cell(m: dict, f: str, with_ci: bool = False) -> str:
    v = m[f]
    if not v.get("n_accepted"):
        return "–"
    return f"{pct(v['coverage'])} / {pct(v['accuracy_on_accepted'])}" + (ci(v.get("accuracy_on_accepted_95ci")) if with_ci else "")


def hybrid_tables() -> None:
    """README tables for the carry-over / hybrid experiment (results/metrics.json -> 'hybrid')."""
    H = json.load(open(ROOT / "results/metrics.json"))["hybrid"]
    for y in ("2024", "2025", "2026"):
        r = H[y]
        print(f"\n#### {y}: {r['n_trials']} trials, {r['n_known']} with a drug already in the {r['known_reference_report']} report, "
              f"{r['n_trials'] - r['n_known']} new")
        print("| Setup | Subset | Purpose | Molecule type | CADRO [95% CI] | Pooled excl. phase [95% CI] | Expert field-checks |")
        print("|---|---|---|---|---|---|---|")
        for key, name in HYB:
            for sub in ("known", "new", "all"):
                s = r["setups"][key][sub]
                m, w = s["metrics"], s["workload"]
                print(f"| {name} | {sub} (n={s['n_trials']}) | {cell(m, 'therapeutic_purpose')} | {cell(m, 'molecule_type')} | "
                      f"{cell(m, 'cadro', True)} | {cell(m, 'pooled_excluding_phase', True)} | "
                      f"{w['expert_field_checks']} / {w['fields_total']} ({pct(w['fraction_field_checks'])}) |")
    print("\n| Year | Setup | Fields needing expert check | Trials needing any check | Auto-accepted fields disagreeing with report |")
    print("|---|---|---|---|---|")
    for y in ("2024", "2025", "2026"):
        for key, name in HYB[1:4]:
            w = H[y]["setups"][key]["all"]["workload"]
            print(f"| {y} | {name} | {w['expert_field_checks']} / {w['fields_total']} ({pct(w['fraction_field_checks'])}) | "
                  f"{w['trials_needing_any_check']} / {w['n_trials']} | {w['auto_accepted_fields_disagreeing_with_report']} "
                  f"({pct(w['auto_accepted_fields_disagreeing_with_report'] / w['fields_total'])}) |")
    print("\nCADRO class distribution, 2026 (gold vs auto-accepted predictions):")
    print("| CADRO class | Report | Qwen v2 | Hybrid v5 | Hybrid v5 + amyloid rule |")
    print("|---|---|---|---|---|")
    st = H["2026"]["setups"]
    for c, v in st["hybrid_v5"]["cadro_distribution_all"].items():
        g = lambda k: st[k]["cadro_distribution_all"].get(c, {}).get("predicted", 0)  # noqa: E731
        print(f"| {c} | {v['gold']:g} | {g('qwen2.5-7b_v2')} | {v['predicted']} | {g('hybrid_v5+amyloid_rule')} |")


if __name__ == "__main__" and "--hybrid" in __import__("sys").argv:
    hybrid_tables()


RUNS = [("qwen2.5-7b_v2", "Qwen 2.5 7B, prompt v2"), ("llama3.1-8b_v3", "Llama 3.1 8B, prompt v3"),
        ("qwen2.5-7b_v4", "Qwen 2.5 7B, prompt v4 (+ChEMBL)"), ("gate-llama3.1-8b_v3+qwen2.5-7b_v2_vgate", "Agreement gate (Llama v3 ∧ Qwen v2)"),
        ("llama3.1-8b_v2", "Llama 3.1 8B, prompt v2"), ("llama3.1-8b_v1", "Llama 3.1 8B, prompt v1")]
SETN = [("2024_heldout", "2024 held-out (44)"), ("2025_all", "2025 dev (182)"), ("2026_heldout", "2026 test, new trials (64)")]


def model_tables() -> None:
    m = json.load(open(ROOT / "results/metrics.json"))
    print("| Setup | Set | Coverage | Agreement [95% CI] | CADRO coverage / agreement [95% CI] | Purpose agr. | Molecule agr. | Trials needing review |")
    print("|---|---|---|---|---|---|---|---|")
    for r, name in RUNS:
        for s, sn in SETN:
            e = m["runs"].get(r, {}).get(s)
            if not e:
                continue
            p, f, w = e["pooled_excluding_phase"], e["fields"], e["workload"]
            cb = e["cadro_bootstrap"]
            print(f"| {name} | {sn} | {pct(p['coverage'])} | {pct(p['accuracy_on_accepted'])}{ci(p.get('accuracy_on_accepted_95ci') or p.get('bootstrap', {}).get('accuracy_on_accepted_95ci'))} | "
                  f"{pct(f['cadro']['coverage'])} / {pct(f['cadro']['accuracy_on_accepted'])}{ci(cb.get('accuracy_on_accepted_95ci'))} | "
                  f"{pct(f['therapeutic_purpose']['accuracy_on_accepted'])} | {pct(f['molecule_type']['accuracy_on_accepted'])} | "
                  f"{pct(w['fraction_trials_needing_review'])} |")
    print("\nChEMBL ablation (CADRO, Qwen 2.5 7B):")
    print("| Set | Trials with a ChEMBL mechanism | v2 | v3 (no ChEMBL) | v4 (+ChEMBL) |")
    print("|---|---|---|---|---|")
    for s, row in m["chembl_ablation_cadro"].items():
        c = lambda k: f"{pct(row[k]['coverage'])} / {pct(row[k]['accuracy_on_accepted'])}{ci(row[k]['accuracy_on_accepted_95ci'])}"  # noqa: E731
        print(f"| {s} | {row['n_with_chembl_mechanism']} / {row['n_trials']} | {c('qwen2.5-7b_v2')} | {c('qwen2.5-7b_v3')} | {c('qwen2.5-7b_v4')} |")
    print("chembl:", m["chembl"])
    print("\nConformal (LTT fixed-sequence, alpha=delta=0.1, calibrated on 2025):")
    print("| Setup | Certified fields (threshold) | 2026 new trials: molecule type cov / agr | 2026 all: pooled-excl-phase cov / agr | Trials needing review, 2026 all |")
    print("|---|---|---|---|---|")
    for r, name in RUNS[:4]:
        c = m["conformal"].get(r)
        if not c:
            continue
        cert = ", ".join(f"{NAMES[f]} ({t})" for f, t in c["thresholds"].items() if t is not None)
        th, ta = c["test"].get("2026_heldout"), c["test"].get("2026_all")
        print(f"| {name} | {cert} | {pct(th['molecule_type']['coverage'])} / {pct(th['molecule_type']['accuracy_on_accepted'])} | "
              f"{pct(ta['pooled_excluding_phase']['coverage'])} / {pct(ta['pooled_excluding_phase']['accuracy_on_accepted'])} | "
              f"{ta['workload']['trials_needing_expert_review']} / {ta['workload']['n_trials']} |")
    print("\nExpert cross-year consistency:")
    for k, v in m["expert_consistency_all_pairs"].items():
        print(k, v["n_trials_in_both_reports"], {f: pct(x["same_label_both_years"]) for f, x in v["fields"].items()})


if __name__ == "__main__" and "--models" in __import__("sys").argv:
    model_tables()
