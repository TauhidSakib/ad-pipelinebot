"""Conformal risk control for abstention (Learn-then-Test, Angelopoulos et al. 2021).

Goal: choose, per field, an acceptance threshold on a confidence score such that the error rate among
auto-accepted labels is <= alpha = 10% with probability >= 1 - delta = 90% (i.e. "accuracy on auto-labelled
trials >= 90% with 90% confidence"), calibrated on the 2025 report and then applied unchanged to other years.

Score of a (trial, field) cell = verified votes for the top label + mean self-reported confidence of those
votes (in [0, 0.999]); for the Llama+Qwen gate, the sum over both models when their top labels agree, else 0.
Candidate thresholds form a FIXED grid (votes k plus confidence offsets {0.9, 0.8, 0.5, 0.0}); each is tested with
a one-sided Clopper-Pearson upper bound on the error among accepted calibration cells at level delta/m
(Bonferroni over the m grid points). The loosest threshold that passes is selected; if none passes, the field
is never auto-accepted.

Assumption: calibration (2025) and test cells are exchangeable. Different report years and trial overlap between
years violate this to some degree, which is why the achieved test accuracy is reported rather than assumed.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import beta

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("phase", "therapeutic_purpose", "molecule_type", "cadro")
ALPHA, DELTA = 0.10, 0.10
OFFSETS = (0.9, 0.8, 0.5, 0.0)


def cp_upper(k: int, n: int, level: float) -> float:
    """One-sided Clopper-Pearson upper confidence bound for a binomial proportion (k errors of n)."""
    if n == 0:
        return 1.0
    return 1.0 if k == n else float(beta.ppf(1 - level, k + 1, n - k))


def cell_scores(rec: dict) -> dict[str, tuple[float, str | None]]:
    """(score, top label) per field for one trial's label record (single model or gate)."""
    out = {}
    for f in FIELDS:
        d = rec["fields"][f]
        top = d["top_label"]
        confs = [s.get("confidence") for s in d["samples"] if s.get("verified") and s.get("label") == top]
        confs = [min(max(float(c), 0.0), 0.999) for c in confs if isinstance(c, (int, float))]
        out[f] = (d["votes"] + (float(np.mean(confs)) if confs else 0.0), top) if top else (0.0, None)
    return out


def gold_ok(gold: str, pred: str | None) -> bool:
    if pred is None:
        return False
    return pred in gold[6:].split(" | ") if gold.startswith("MULTI:") else pred == gold


def table(labels: Path, year: int, subset: str = "all") -> pd.DataFrame:
    """One row per evaluable (trial, field) cell: score, top label, correct?"""
    gold = pd.read_csv(ROOT / f"data/gold/gold_{year}.csv", keep_default_na=False).set_index("nct_id")
    keep = set(gold.index)
    if subset == "heldout":
        keep -= set(pd.read_csv(ROOT / f"data/gold/gold_{2024 if year == 2025 else 2025}.csv").nct_id)
    rows = []
    for line in open(labels):
        rec = json.loads(line)
        if rec["nct_id"] not in keep:
            continue
        for f, (score, top) in cell_scores(rec).items():
            g = gold.loc[rec["nct_id"], f]
            rows.append({"nct_id": rec["nct_id"], "field": f, "score": score, "top": top,
                         "evaluable": g not in ("", "NA"), "correct": gold_ok(g, top)})
    return pd.DataFrame(rows)


def calibrate(cal: pd.DataFrame, max_votes: int, method: str = "fixed_sequence") -> dict:
    """Per-field LTT threshold selection on calibration cells.

    fixed_sequence (default): test grid points from strictest to loosest, each at level delta, and stop at the first
    failure (valid family-wise control for a pre-ordered sequence). bonferroni: test all m points at delta/m.
    """
    grid = sorted({k + o for k in range(1, max_votes + 1) for o in OFFSETS}, reverse=True)  # strict -> loose
    level = DELTA / len(grid) if method == "bonferroni" else DELTA
    out = {}
    for f in FIELDS:
        c = cal[(cal.field == f) & cal.evaluable]
        chosen, tested = None, []
        for t in grid:
            acc = c[(c.score >= t) & c.top.notna()]
            n, k = len(acc), int((~acc.correct).sum())
            ucb = cp_upper(k, n, level)
            tested.append({"threshold": t, "n_accepted": n, "errors": k, "error_ucb": ucb})
            if ucb <= ALPHA:
                chosen = t
            elif method == "fixed_sequence":
                break
        out[f] = {"threshold": chosen, "method": method, "n_grid": len(grid), "per_test_level": level, "grid": tested}
    return out


def apply(df: pd.DataFrame, thr: dict) -> dict:
    """Coverage / accuracy / workload on a set with fixed thresholds."""
    res, all_acc = {}, []
    df = df.copy()
    df["accepted"] = df.apply(lambda r: thr[r.field]["threshold"] is not None and r.top is not None
                              and r.score >= thr[r.field]["threshold"], axis=1)
    for f in FIELDS:
        d = df[(df.field == f) & df.evaluable]
        a = d[d.accepted]
        res[f] = {"n": len(d), "coverage": float(d.accepted.mean()) if len(d) else None,
                  "accuracy_on_accepted": float(a.correct.mean()) if len(a) else None, "n_accepted": len(a)}
        if f != "phase":
            all_acc.append(a)
    hard = df[(df.field != "phase") & df.evaluable]
    acc = pd.concat(all_acc) if all_acc else pd.DataFrame(columns=df.columns)
    res["pooled_excluding_phase"] = {"coverage": float(hard.accepted.mean()),
                                     "accuracy_on_accepted": float(acc.correct.mean()) if len(acc) else None,
                                     "n_accepted": len(acc), "n_cells": len(hard)}
    by_trial = df.groupby("nct_id").accepted.all()
    res["workload"] = {"n_trials": int(by_trial.size), "trials_needing_expert_review": int((~by_trial).sum()),
                       "fraction_trials_needing_review": float((~by_trial).mean())}
    return res


def run(labels: Path, max_votes: int, test_sets: list[tuple[int, str]], method: str = "fixed_sequence") -> dict:
    """Calibrate on 2025 (all trials) and evaluate on each test set."""
    thr = calibrate(table(labels, 2025), max_votes, method)
    out = {"alpha": ALPHA, "delta": DELTA, "method": method, "calibration_set": "2025 report, all 182 trials",
           "thresholds": {f: thr[f]["threshold"] for f in FIELDS}, "calibration": thr, "test": {}}
    out["calibration_fit"] = apply(table(labels, 2025), thr)
    for year, subset in test_sets:
        gp = ROOT / f"data/gold/gold_{year}.csv"
        if gp.exists():
            try:
                t = table(labels, year, subset)
                gold = set(pd.read_csv(gp).nct_id)
                if subset == "heldout":
                    gold -= set(pd.read_csv(ROOT / "data/gold/gold_2025.csv").nct_id)
                if t.empty or t.nct_id.nunique() < len(gold):  # partial label coverage: not a valid test set
                    continue
                out["test"][f"{year}_{subset}"] = apply(t, thr)
            except KeyError:
                pass
    return out


def main() -> None:
    tests = [(2026, "all"), (2026, "heldout"), (2024, "heldout")]  # 2023 not labelled (expert-consistency only)
    res = {}
    for p in sorted((ROOT / "data/outputs").glob("labels_*_v*.jsonl")):
        name = p.stem.removeprefix("labels_")
        if name.endswith("_v1"):
            continue
        cal = table(p, 2025)
        if cal.empty or cal.nct_id.nunique() < len(pd.read_csv(ROOT / "data/gold/gold_2025.csv")):
            print(name, "skipped: does not label all 2025 calibration trials")
            continue
        res[name] = run(p, 8 if "gate" in name else 4, tests)
        res[name]["bonferroni_variant"] = run(p, 8 if "gate" in name else 4, tests, "bonferroni")
        res[name]["bonferroni_variant"].pop("calibration")
        print(name, {f: res[name]["thresholds"][f] for f in FIELDS})
        for k, v in res[name]["test"].items():
            pe = v["pooled_excluding_phase"]
            print(f"   {k}: n={v['workload']['n_trials']} cov={pe['coverage']:.2f} acc={pe['accuracy_on_accepted']} review={v['workload']['fraction_trials_needing_review']:.2f}")
    json.dump(res, open(ROOT / "results/conformal.json", "w"), indent=1)


if __name__ == "__main__":
    main()
