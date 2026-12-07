"""Figures: coverage-vs-accuracy curve (main figure) from results/metrics.json."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"phase": "Phase", "therapeutic_purpose": "Therapeutic purpose",
         "molecule_type": "Biologic vs small molecule", "cadro": "CADRO category"}
COLORS = {"phase": "#8c8c8c", "therapeutic_purpose": "#1f77b4", "molecule_type": "#2ca02c", "cadro": "#d62728"}


def main() -> None:
    m = json.load(open(ROOT / "results/metrics.json"))
    m = m.get("primary", m)
    fig, ax = plt.subplots(figsize=(6.4, 4.6), dpi=150)
    for f, fm in m["fields"].items():
        pts = [p for p in fm["coverage_accuracy_curve"] if p["accuracy_on_accepted"] is not None]
        xs = [p["coverage"] * 100 for p in pts]
        ys = [p["accuracy_on_accepted"] * 100 for p in pts]
        ax.plot(xs, ys, "-o", color=COLORS[f], label=f"{NAMES[f]} (n={fm['n_evaluable']})", lw=1.8, ms=4)
        for p, x, y in zip(pts, xs, ys):
            if p["min_votes"] == 3:
                ax.scatter([x], [y], s=110, facecolors="none", edgecolors=COLORS[f], lw=1.5, zorder=3)
        base = fm["baseline_majority_accuracy"] * 100
        ax.axhline(base, color=COLORS[f], ls=":", lw=0.9, alpha=0.7)
    ax.set_xlabel("Coverage: % of trials labelled automatically")
    ax.set_ylabel("Agreement with 2025 report on those trials (%)")
    ax.set_title(f"Coverage vs. agreement ({m['model']}, {m['n_trials_labelled']} trials)", fontsize=10)
    ax.set_xlim(0, 102)
    ax.set_ylim(0, 102)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, loc="lower left", frameon=False)
    ax.text(101, 1.5, "points: >=4,3,2,1 of 4 verified votes; circled = operating point (>=3)\n"
            "dotted: majority-class baseline", ha="right", fontsize=6.5, color="#555")
    fig.tight_layout()
    out = ROOT / "results/figures"
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "coverage_accuracy.png")
    print("wrote", out / "coverage_accuracy.png")
    cadro_confusion()


def cadro_confusion(run: str | None = None, sets: tuple[str, ...] = ("2024_heldout", "2026_heldout")) -> None:
    """CADRO confusion matrix (rows: report label; columns: auto-accepted label or ABSTAIN), pooled over all
    trials outside the 2025 development set. Row-normalised colours, counts printed."""
    import pandas as pd
    import yaml
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    run = run or cfg.get("primary_run")
    frames = [pd.read_csv(ROOT / "results/runs" / f"{run}__{s}" / "per_trial.csv", keep_default_na=False)
              for s in sets if (ROOT / "results/runs" / f"{run}__{s}" / "per_trial.csv").exists()]
    if not frames:
        return
    d = pd.concat(frames).drop_duplicates("nct_id")
    _confusion(d, f"CADRO confusion, {run}, trials outside the 2025 dev set", "cadro_confusion.png")


def _confusion(d, title: str, fname: str) -> None:
    """Row-normalised confusion (report label x auto-accepted label / ABSTAIN), counts printed.
    d needs columns gold_cadro and pred_cadro."""
    import pandas as pd
    d = d[~d.gold_cadro.isin(["", "NA"]) & ~d.gold_cadro.str.startswith("MULTI:")]
    rows = d.gold_cadro.value_counts().index.tolist()
    cols = [c for c in rows] + sorted(set(d.pred_cadro) - set(rows) - {"ABSTAIN"}) + ["ABSTAIN"]
    ct = pd.crosstab(d.gold_cadro, d.pred_cadro).reindex(index=rows, columns=cols, fill_value=0)
    norm = ct.div(ct.sum(axis=1), axis=0)
    fig, ax = plt.subplots(figsize=(10, 7.5), dpi=150)
    ax.imshow(norm.values, cmap="Blues", vmin=0, vmax=1, aspect="auto")
    for i in range(ct.shape[0]):
        for j in range(ct.shape[1]):
            v = ct.values[i, j]
            if v:
                ax.text(j, i, str(v), ha="center", va="center", fontsize=7,
                        color="white" if norm.values[i, j] > 0.5 else "black")
    short = lambda x: x.replace("Lipids and Lipoprotein Receptors", "lipids").replace("Synaptic Plasticity/Neuroprotection", "Synaptic/neuroprot.")  # noqa: E731
    ax.set_xticks(range(len(cols)), [short(c) for c in cols], rotation=60, ha="right", fontsize=7)
    ax.set_yticks(range(len(rows)), [f"{short(r)} (n={ct.loc[r].sum()})" for r in rows], fontsize=7)
    ax.set_xlabel("Model output (auto-accepted label, or ABSTAIN = flagged for review)")
    ax.set_ylabel("Report CADRO label")
    acc = (d.pred_cadro == d.gold_cadro).sum()
    ax.set_title(f"{title} (n={len(d)}; {acc} correct auto-labels, {(d.pred_cadro == 'ABSTAIN').sum()} abstained)", fontsize=9)
    fig.tight_layout()
    fig.savefig(ROOT / "results/figures" / fname)
    plt.close(fig)
    print("wrote", ROOT / "results/figures" / fname)


def hybrid_figures() -> None:
    """Workload per setup and year (results/metrics.json 'hybrid') + CADRO confusion of the hybrid on new drugs
    in the clean test years 2024+2025 (results/hybrid_per_trial.csv)."""
    import pandas as pd
    m = json.load(open(ROOT / "results/metrics.json")).get("hybrid")
    pt = ROOT / "results/hybrid_per_trial.csv"
    if not m or not pt.exists():
        return
    setups = [("qwen2.5-7b_v2", "Qwen v2 alone"), ("carry_over+qwen_v2", "Carry-over + Qwen v2"),
              ("hybrid_v5", "Carry-over + Qwen v5 (hybrid)")]
    years = ["2024", "2025", "2026"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    width = 0.8 / (len(setups) + 1)
    for k, (key, title) in enumerate([("fraction_field_checks", "Fields needing an expert check"),
                                      ("wrong_frac", "Auto-accepted fields that disagree with the report")]):
        ax = axes[k]
        bars = [("all", "Expert reviews everything")] + setups if k == 0 else setups
        for i, (s, lab) in enumerate(bars):
            vals = []
            for y in years:
                if s == "all":
                    vals.append(1.0)
                    continue
                w = m[y]["setups"][s]["all"]["workload"]
                vals.append(w["fraction_field_checks"] if k == 0 else w["auto_accepted_fields_disagreeing_with_report"] / w["fields_total"])
            xs = [j + (i - (len(bars) - 1) / 2) * width for j in range(len(years))]
            b = ax.bar(xs, [100 * v for v in vals], width, label=lab, color=["#bbbbbb", "#9ecae1", "#4292c6", "#08519c"][i + (0 if k == 0 else 1)])
            for x, v in zip(xs, vals):
                ax.text(x, 100 * v + (2 if k == 0 else 0.3), f"{100 * v:.0f}", ha="center", fontsize=7)
        ax.set_xticks(range(len(years)), ["2024 (clean)", "2025 (clean)", "2026 (seen*)"])
        ax.set_ylabel("% of all fields (4 per trial)")
        ax.set_title(title, fontsize=9)
        ax.set_ylim(0, 125 if k == 0 else 22)
        ax.legend(fontsize=7, loc="upper center", ncol=2, frameon=False)
    fig.suptitle("Expert workload and residual disagreement (*2026 was seen before prompt v5 / amyloid rule were written)", fontsize=9)
    fig.tight_layout()
    fig.savefig(ROOT / "results/figures/workload.png")
    plt.close(fig)
    print("wrote", ROOT / "results/figures/workload.png")
    d = pd.read_csv(pt, keep_default_na=False)
    d = d[(~d.known.astype(str).isin(["True"])) & d.year.isin([2024, 2025])]
    d = d.assign(pred_cadro=d["hybrid_v5__cadro"].replace("", "ABSTAIN"))
    _confusion(d, "CADRO confusion, hybrid (prompt v5) on NEW drugs, 2024+2025", "cadro_confusion_new_drugs.png")


if __name__ == "__main__":
    main()
    hybrid_figures()
