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
    ax.set_title(f"CADRO confusion, {run}, trials outside the 2025 dev set (n={len(d)}; "
                 f"{acc} correct auto-labels, {(d.pred_cadro == 'ABSTAIN').sum()} abstained)", fontsize=9)
    fig.tight_layout()
    fig.savefig(ROOT / "results/figures/cadro_confusion.png")
    print("wrote", ROOT / "results/figures/cadro_confusion.png")


if __name__ == "__main__":
    main()
