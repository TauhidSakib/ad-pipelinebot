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


if __name__ == "__main__":
    main()
