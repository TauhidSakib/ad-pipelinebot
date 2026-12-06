"""Evaluate every labelled run on the 2025 report (development set) and the 2024-only trials (held-out set),
compute the expert cross-year consistency ceiling, and write results/summary.json + results/figures/comparison.png.

Held-out definition: trials listed in the 2024 report but not in the 2025 report (44 trials). Prompts v1-v3 were
written while looking only at 2025 results; the 2024 tables were not parsed until after prompt v2 was frozen, and
v3 was frozen before any 2024 evaluation.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("phase", "therapeutic_purpose", "molecule_type", "cadro")
NAMES = {"phase": "Phase", "therapeutic_purpose": "Purpose", "molecule_type": "Biologic/small mol.", "cadro": "CADRO"}
SETS = [("2025_all", 2025, "all", "2025 report (dev, n=182)"), ("2024_heldout", 2024, "heldout", "2024-only (held-out, n=44)")]


def runs() -> list[tuple[str, Path]]:
    """All label files that cover the needed trials, as (run name, path)."""
    out = []
    for p in sorted((ROOT / "data/outputs").glob("labels_*_v*.jsonl")):
        out.append((p.stem.removeprefix("labels_"), p))
    return out


def evaluate(run: str, path: Path, year: int, subset: str) -> dict | None:
    """Run evaluate.py for one (run, set); None if the run lacks those trials."""
    out = ROOT / "results/runs" / f"{run}__{year}_{subset}"
    r = subprocess.run([sys.executable, str(ROOT / "src/evaluate.py"), "--labels", str(path), "--year", str(year),
                        "--subset", subset, "--out", str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    return json.load(open(out / "metrics.json"))


def expert_ceiling() -> dict:
    """Agreement of the report with itself across years, on trials present in both the 2024 and 2025 reports."""
    a = pd.read_csv(ROOT / "data/gold/gold_2024.csv", keep_default_na=False).set_index("nct_id")
    b = pd.read_csv(ROOT / "data/gold/gold_2025.csv", keep_default_na=False).set_index("nct_id")
    both = a.index.intersection(b.index)
    out = {"n_trials_in_both_reports": len(both), "fields": {}}
    for f in FIELDS:
        pairs = [(a.loc[n, f], b.loc[n, f]) for n in both if a.loc[n, f] not in ("", "NA") and b.loc[n, f] not in ("", "NA")]
        out["fields"][f] = {"n": len(pairs), "same_label_both_years": sum(x == y for x, y in pairs) / len(pairs)}
    return out


def main() -> None:
    summary = {"expert_ceiling": expert_ceiling(), "runs": {}}
    for run, path in runs():
        summary["runs"][run] = {}
        for key, year, subset, _ in SETS:
            m = evaluate(run, path, year, subset)
            if m is None:
                continue
            summary["runs"][run][key] = {
                "n_trials": m["n_trials_labelled"],
                "fields": {f: {k: m["fields"][f][k] for k in ("coverage", "accuracy_on_accepted",
                               "accuracy_all_abstain_wrong", "baseline_llm_no_abstention_accuracy",
                               "baseline_majority_accuracy") } | {k: m["fields"][f].get(k) for k in ("baseline_rule_accuracy",)}
                           for f in FIELDS},
                "pooled_excluding_phase": m["pooled_excluding_phase"],
                "cadro_bootstrap": m["fields"]["cadro"]["bootstrap"],
                "evidence": m["evidence"],
            }
    (ROOT / "results").mkdir(exist_ok=True)
    json.dump(summary, open(ROOT / "results/summary.json", "w"), indent=2)

    # Figure: agreement on accepted labels (bars) and coverage (text), per run and set, CADRO + pooled-excl-phase.
    names = [r for r in summary["runs"] if all(k in summary["runs"][r] for k, *_ in SETS)]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), dpi=150, sharey=True)
    colors = ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3"]
    for ax, (metric_key, title) in zip(axes, [("cadro", "CADRO category"), ("pooled", "Purpose + molecule type + CADRO")]):
        width = 0.8 / max(1, len(names))
        for i, r in enumerate(names):
            ys, covs, cis = [], [], []
            for key, *_ in SETS:
                d = summary["runs"][r][key]
                if metric_key == "cadro":
                    ys.append(d["fields"]["cadro"]["accuracy_on_accepted"]); covs.append(d["fields"]["cadro"]["coverage"])
                    cis.append(d["cadro_bootstrap"]["accuracy_on_accepted_95ci"])
                else:
                    p = d["pooled_excluding_phase"]
                    ys.append(p["accuracy_on_accepted"]); covs.append(p["coverage"])
                    cis.append(p["bootstrap"]["accuracy_on_accepted_95ci"])
            xs = [j + (i - (len(names) - 1) / 2) * width for j in range(len(SETS))]
            err = [[y - c[0] for y, c in zip(ys, cis)], [c[1] - y for y, c in zip(ys, cis)]]
            ax.bar(xs, [y * 100 for y in ys], width * 0.95, color=colors[i % len(colors)], label=r,
                   yerr=[[e * 100 for e in err[0]], [e * 100 for e in err[1]]], capsize=2, error_kw={"lw": 0.8})
            for x, y, c in zip(xs, ys, covs):
                ax.text(x, 2, f"cov\n{c:.0%}", ha="center", va="bottom", fontsize=6, color="white")
        ceil = summary["expert_ceiling"]["fields"]
        if metric_key == "cadro":
            ax.axhline(ceil["cadro"]["same_label_both_years"] * 100, color="k", ls="--", lw=0.9)
            ax.text(len(SETS) - 0.5, ceil["cadro"]["same_label_both_years"] * 100 + 1, "expert 2024↔2025 consistency",
                    ha="right", fontsize=7)
        ax.set_xticks(range(len(SETS)), [s[3] for s in SETS], fontsize=8)
        ax.set_title(title, fontsize=10)
        ax.set_ylim(0, 105)
        ax.grid(axis="y", alpha=0.25)
    axes[0].set_ylabel("Agreement with report on accepted labels (%)")
    axes[0].legend(fontsize=7, frameon=False, loc="upper right")
    fig.suptitle("Agreement on auto-accepted labels (bars, 95% bootstrap CI); coverage printed in bars", fontsize=9)
    fig.tight_layout()
    fig.savefig(ROOT / "results/figures/comparison.png")
    print(json.dumps({r: {k: {"cov": round(v["pooled_excluding_phase"]["coverage"], 3),
                              "acc": round(v["pooled_excluding_phase"]["accuracy_on_accepted"], 3),
                              "cadro_cov": round(v["fields"]["cadro"]["coverage"], 3),
                              "cadro_acc": round(v["fields"]["cadro"]["accuracy_on_accepted"], 3)}
                          for k, v in d.items()} for r, d in summary["runs"].items()}, indent=1))
    print(summary["expert_ceiling"])


if __name__ == "__main__":
    main()
