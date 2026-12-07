"""Evaluate model labels against the 2025 report (gold).

Per field: accuracy on all evaluable trials (abstentions counted wrong), coverage, and accuracy on
accepted (non-abstained) trials; macro-F1 for CADRO. Baselines: (a) same LLM greedy, no abstention;
(b) keyword rules for CADRO and therapeutic purpose; (c) majority class. Coverage-vs-accuracy curve
from vote thresholds 1..4. Writes results/metrics.json and results/disagreements.csv.

Gold cells that are NA (undisclosed in the report) are excluded from that field. For a trial whose
report rows give several labels (MULTI:...; one trial, DIAN-TU), any listed label counts as correct.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.metrics import f1_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from label import ABSTAIN, load_snapshot  # noqa: E402
from schema import FIELDS, load_schema  # noqa: E402
from verify import normalise_ws, record_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# Keyword baseline for CADRO, checked in order on the lower-cased record text. Written from general
# pharmacology vocabulary, not tuned on the gold labels.
CADRO_RULES: list[tuple[str, str]] = [
    (r"\btau\b|tauopathy|microtubule", "Tau"),
    (r"amyloid|a[βb]eta|\bab42|\bbace|secretase|plaque", "Amyloid beta"),
    (r"inflamm|microglia|cytokine|trem2|nlrp3|tnf|interleukin|immun", "Inflammation"),
    (r"apoe|apolipoprotein|lipid|cholesterol", "APOE, Lipids and Lipoprotein Receptors"),
    (r"oxidative|antioxidant|reactive oxygen|free radical", "Oxidative Stress"),
    (r"insulin|glucose|mitochond|metabolic|ketone|bioenerget", "Metabolism and Bioenergetics"),
    (r"blood flow|vascular|cerebrovascular|blood pressure", "Vasculature"),
    (r"growth factor|hormone|estrogen|testosterone|bdnf|ngf", "Growth Factors and Hormones"),
    (r"sleep|circadian|orexin|melatonin", "Circadian Rhythm"),
    (r"microbiome|gut", "Gut-Brain Axis"),
    (r"neurogenesis|stem cell", "Neurogenesis"),
    (r"autophag|proteasome|proteostasis|aggregat", "Proteostasis/Proteinopathies"),
    (r"synap|neuroprotect", "Synaptic Plasticity/Neuroprotection"),
    (r"receptor|cholinergic|cholinesterase|serotonin|dopamin|glutamat|nmda|muscarinic|adrenergic|agitation|psychosis|antipsychotic|antidepress", "Neurotransmitter Receptors"),
]
PURPOSE_RULES = [
    (r"agitation|psychosis|depress|apathy|sleep disturb|insomnia|neuropsychiatric|behavio", "Neuropsychiatric symptom treatment"),
    (r"amyloid|tau|disease[- ]modif|slow(ing)? (of )?(clinical )?(decline|progression)|biomarker", "DTT"),
]


def rule_label(text: str, rules: list[tuple[str, str]], default: str) -> str:
    """First matching keyword rule wins; `default` if none match."""
    low = text.lower()
    for pat, lab in rules:
        if re.search(pat, low):
            return lab
    return default


def gold_ok(gold: str, pred: str | None) -> bool:
    """Correct if pred equals gold, or is one of the labels of a MULTI gold cell."""
    if pred is None:
        return False
    if gold.startswith("MULTI:"):
        return pred in gold[6:].split(" | ")
    return pred == gold


def evaluable(gold: str) -> bool:
    return gold not in ("", "NA")


def field_metrics(df: pd.DataFrame, field: str, labels: list[str]) -> dict:
    """Metrics for one field over trials with evaluable gold."""
    d = df[df[f"gold_{field}"].map(evaluable)]
    n = len(d)
    acc = d.apply(lambda r: r[f"pred_{field}"] != ABSTAIN and gold_ok(r[f"gold_{field}"], r[f"pred_{field}"]), axis=1)
    covered = d[f"pred_{field}"] != ABSTAIN
    greedy = d.apply(lambda r: gold_ok(r[f"gold_{field}"], r[f"greedy_{field}"]), axis=1)
    out = {
        "n_evaluable": int(n),
        "coverage": float(covered.mean()),
        "accuracy_all_abstain_wrong": float(acc.mean()),
        "accuracy_on_accepted": float(acc[covered].mean()) if covered.any() else None,
        "n_accepted": int(covered.sum()),
        "baseline_llm_no_abstention_accuracy": float(greedy.mean()),
        "majority_class": d[f"gold_{field}"].mode().iloc[0],
        "baseline_majority_accuracy": float((d[f"gold_{field}"] == d[f"gold_{field}"].mode().iloc[0]).mean()),
    }
    if field in ("cadro", "therapeutic_purpose"):
        out["baseline_rule_accuracy"] = float(d.apply(lambda r: gold_ok(r[f"gold_{field}"], r[f"rule_{field}"]), axis=1).mean())
    if field == "cadro":
        single = d[~d.gold_cadro.str.startswith("MULTI:")]
        y = single.gold_cadro
        def f1(pred: pd.Series) -> float:
            return float(f1_score(y, pred.fillna("NONE"), labels=sorted(set(y)), average="macro", zero_division=0))
        out["macro_f1_accepted_abstain_wrong"] = f1(single.pred_cadro)
        out["macro_f1_llm_no_abstention"] = f1(single.greedy_cadro)
        out["macro_f1_rule"] = f1(single.rule_cadro)
        out["macro_f1_note"] = "over the gold classes present; MULTI trial excluded; ABSTAIN counts as wrong"
    # coverage-vs-accuracy: accept if votes >= k (k=4..1), using the top verified label
    curve = []
    for k in (4, 3, 2, 1):
        acc_k = d.apply(lambda r: r[f"votes_{field}"] >= k and gold_ok(r[f"gold_{field}"], r[f"top_{field}"]), axis=1)
        cov_k = d[f"votes_{field}"] >= k
        curve.append({"min_votes": k, "coverage": float(cov_k.mean()),
                      "accuracy_on_accepted": float(acc_k[cov_k].mean()) if cov_k.any() else None})
    out["coverage_accuracy_curve"] = curve
    return out


def bootstrap_ci(df: pd.DataFrame, fields: list[str], n_boot: int = 2000, seed: int = 0) -> dict:
    """95% percentile bootstrap CI (resampling trials) for coverage and agreement-on-accepted, pooled over `fields`."""
    rng = np.random.default_rng(seed)
    per = []  # per trial: (n evaluable cells, n accepted, n accepted & correct)
    for _, r in df.iterrows():
        cells = [(r[f"gold_{f}"], r[f"pred_{f}"]) for f in fields if evaluable(r[f"gold_{f}"])]
        acc = [(g, p) for g, p in cells if p != ABSTAIN]
        per.append((len(cells), len(acc), sum(gold_ok(g, p) for g, p in acc)))
    a = np.array(per, dtype=float)
    covs, accs = [], []
    for _ in range(n_boot):
        b = a[rng.integers(0, len(a), len(a))]
        covs.append(b[:, 1].sum() / max(1, b[:, 0].sum()))
        accs.append(b[:, 2].sum() / max(1, b[:, 1].sum()))
    q = lambda x: [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]  # noqa: E731
    return {"coverage_95ci": q(covs), "accuracy_on_accepted_95ci": q(accs), "n_boot": n_boot}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default=None, help="labels jsonl (default: config paths.labels)")
    ap.add_argument("--year", type=int, default=2025, help="gold report year")
    ap.add_argument("--subset", default="all", choices=["all", "heldout", "overlap"],
                    help="heldout = trials of this year NOT in the 2025 (development) report")
    ap.add_argument("--out", default=None, help="results dir (default: config paths.results)")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    schema = load_schema(ROOT / cfg["paths"]["schema"])
    gold = pd.read_csv(ROOT / f"data/gold/gold_{args.year}.csv", keep_default_na=False).set_index("nct_id")
    keep = set(gold.index)
    if args.subset != "all":
        # heldout = trials NOT in the 2025 report (the development set); for 2025 itself: not in 2024.
        other = set(pd.read_csv(ROOT / f"data/gold/gold_{2024 if args.year == 2025 else 2025}.csv").nct_id)
        keep = keep - other if args.subset == "heldout" else keep & other
    labels_path = Path(args.labels) if args.labels else ROOT / cfg["paths"]["labels"]
    preds = [p for p in (json.loads(l) for l in open(labels_path)) if p["nct_id"] in keep]
    missing = keep - {p["nct_id"] for p in preds}
    if missing:
        raise SystemExit(f"{len(missing)} gold trials have no labels in {labels_path}")
    studies = load_snapshot()
    index_date = f"{args.year}-01-01"
    rows = []
    for p in preds:
        g = gold.loc[p["nct_id"]]
        text = record_text(studies[p["nct_id"]])
        upd = studies[p["nct_id"]]["protocolSection"]["statusModule"].get("lastUpdatePostDateStruct", {}).get("date", "")
        row = {"nct_id": p["nct_id"], "agent": g.agent, "updated_after_index": upd > index_date,
               "rule_cadro": rule_label(text, CADRO_RULES, "Neurotransmitter Receptors"),
               "rule_therapeutic_purpose": rule_label(text, PURPOSE_RULES, "Cognitive enhancement")}
        for f in FIELDS:
            pf = p["fields"][f]
            row.update({f"gold_{f}": g[f], f"pred_{f}": pf["label"], f"greedy_{f}": pf["greedy_label"],
                        f"top_{f}": pf["top_label"], f"votes_{f}": pf["votes"], f"evidence_{f}": pf["evidence_quote"]})
        rows.append(row)
    df = pd.DataFrame(rows)
    res = Path(args.out) if args.out else ROOT / cfg["paths"]["results"]
    res.mkdir(parents=True, exist_ok=True)
    df.to_csv(res / "per_trial.csv", index=False)

    metrics = {"model": preds[0].get("model", cfg["model"]), "prompt_version": preds[0].get("prompt_version"),
               "labels_file": str(labels_path.relative_to(ROOT)) if labels_path.is_relative_to(ROOT) else str(labels_path),
               "gold_year": args.year, "subset": args.subset,
               "n_trials_labelled": len(df), "schema_version": cfg["schema_version"],
               "snapshot": (ROOT / "data/raw/SNAPSHOT").read_text().strip(), "fields": {}}
    for f in FIELDS:
        metrics["fields"][f] = field_metrics(df, f, list(schema[f].labels))

    # Pooled headline over all (trial, field) cells with evaluable gold.
    cells = [(r[f"gold_{f}"], r[f"pred_{f}"]) for _, r in df.iterrows() for f in FIELDS if evaluable(r[f"gold_{f}"])]
    acc_cells = [(g, p) for g, p in cells if p != ABSTAIN]
    metrics["pooled"] = {
        "n_cells": len(cells),
        "coverage": len(acc_cells) / len(cells),
        "accuracy_on_accepted": sum(gold_ok(g, p) for g, p in acc_cells) / max(1, len(acc_cells)),
        "flagged_for_review": 1 - len(acc_cells) / len(cells),
    }
    # Same, excluding phase (phase is copied almost verbatim from a structured registry field and inflates the pool).
    hard = [(g, p) for _, r in df.iterrows() for f in FIELDS if f != "phase" and evaluable(r[f"gold_{f}"])
            for g, p in [(r[f"gold_{f}"], r[f"pred_{f}"])]]
    hard_acc = [(g, p) for g, p in hard if p != ABSTAIN]
    metrics["pooled_excluding_phase"] = {
        "n_cells": len(hard),
        "coverage": len(hard_acc) / len(hard),
        "accuracy_on_accepted": sum(gold_ok(g, p) for g, p in hard_acc) / max(1, len(hard_acc)),
        "flagged_for_review": 1 - len(hard_acc) / len(hard),
    }
    hard_fields = [f for f in FIELDS if f != "phase"]
    metrics["pooled_excluding_phase"]["bootstrap"] = bootstrap_ci(df, hard_fields)
    metrics["fields"]["cadro"]["bootstrap"] = bootstrap_ci(df, ["cadro"])
    # Registry drift: same metric for trials whose record changed after the report's index date vs not.
    by_upd = {}
    for flag, sub in df.groupby("updated_after_index"):
        cells = [(r[f"gold_{f}"], r[f"pred_{f}"]) for _, r in sub.iterrows() for f in hard_fields if evaluable(r[f"gold_{f}"])]
        acc = [(g, p) for g, p in cells if p != ABSTAIN]
        by_upd["updated_after_index" if flag else "not_updated_since_index"] = {
            "n_trials": len(sub), "coverage": len(acc) / max(1, len(cells)),
            "accuracy_on_accepted": sum(gold_ok(g, p) for g, p in acc) / max(1, len(acc))}
    metrics["registry_drift_stratified_excluding_phase"] = by_upd
    # Workload: how many trials still need an expert (any field abstained), vs reviewing every trial.
    need = df.apply(lambda r: any(r[f"pred_{f}"] == ABSTAIN for f in FIELDS), axis=1)
    wrong_auto = sum(1 for _, r in df.iterrows() for f in FIELDS
                     if evaluable(r[f"gold_{f}"]) and r[f"pred_{f}"] != ABSTAIN and not gold_ok(r[f"gold_{f}"], r[f"pred_{f}"]))
    n_cells_abstained = sum(1 for _, r in df.iterrows() for f in FIELDS if r[f"pred_{f}"] == ABSTAIN)
    metrics["workload"] = {
        "n_trials": len(df), "trials_needing_expert_review": int(need.sum()),
        "fraction_trials_needing_review": float(need.mean()),
        "fields_needing_review": n_cells_abstained, "fields_total": len(df) * len(FIELDS),
        "fraction_fields_needing_review": n_cells_abstained / (len(df) * len(FIELDS)),
        "auto_accepted_fields_disagreeing_with_report": wrong_auto,
        "note": "baseline workload = all trials reviewed by an expert (fraction 1.0)"}
    # Trials fully automatic: every evaluable field accepted.
    def fully(r: pd.Series) -> bool:
        return all(r[f"pred_{f}"] != ABSTAIN for f in FIELDS if evaluable(r[f"gold_{f}"]))
    full = df[df.apply(fully, axis=1)]
    full_ok = full.apply(lambda r: all(gold_ok(r[f"gold_{f}"], r[f"pred_{f}"]) for f in FIELDS if evaluable(r[f"gold_{f}"])), axis=1)
    metrics["trial_level"] = {
        "fraction_trials_all_fields_accepted": len(full) / len(df),
        "fraction_of_those_with_all_fields_matching_report": float(full_ok.mean()) if len(full) else None,
    }
    # How often accepted mechanism-field evidence is only the intervention's name (weak evidence).
    n_mech = n_name = 0
    for p in preds:
        ivs = studies[p["nct_id"]]["protocolSection"].get("armsInterventionsModule", {}).get("interventions", [])
        names = [normalise_ws(x).lower() for iv in ivs for x in [iv.get("name", "")] + iv.get("otherNames", []) if x]
        for f in ("therapeutic_purpose", "molecule_type", "cadro"):
            q = p["fields"][f]["evidence_quote"]
            if p["fields"][f]["label"] == ABSTAIN or not q:
                continue
            n_mech += 1
            core = normalise_ws(q).lower().replace("drug:", "").replace("biological:", "").strip(" -.")
            n_name += any(core == x or (x in core and len(core) <= len(x) + 12) for x in names)
    samples = [s for p in preds for f in FIELDS for s in p["fields"][f]["samples"]]
    metrics["evidence"] = {
        "n_field_samples": len(samples),
        "fraction_valid_label": sum(s["label"] is not None for s in samples) / len(samples),
        "fraction_quote_verified": sum(bool(s["verified"]) for s in samples) / len(samples),
        "fraction_trials_all_4_samples_valid_json": sum(p["n_valid_samples"] == 4 for p in preds) / len(preds),
        "n_accepted_mechanism_field_labels": n_mech,
        "fraction_accepted_mechanism_evidence_is_agent_name_only": n_name / max(1, n_mech),
    }
    m = metrics["fields"]["cadro"]
    metrics["headline_cadro"] = (
        f"On {m['coverage']:.0%} of trials the model labels the CADRO category automatically with "
        f"{m['accuracy_on_accepted']:.0%} agreement with the expert report; the remaining "
        f"{1 - m['coverage']:.0%} are flagged for human review.")
    pm = metrics["pooled"]
    metrics["headline_pooled"] = (
        f"Across {len(FIELDS)} fields x {len(df)} trials, the model labels {pm['coverage']:.0%} of cells automatically "
        f"with {pm['accuracy_on_accepted']:.0%} agreement with the expert report; the remaining "
        f"{pm['flagged_for_review']:.0%} are flagged for human review.")
    upd = [s["protocolSection"]["statusModule"].get("lastUpdatePostDateStruct", {}).get("date", "")
           for n, s in studies.items() if n in set(df.nct_id)]
    metrics["registry_drift"] = {"report_index_date": "2025-01-01",
                                 "n_gold_trials_updated_after_index": sum(d > "2025-01-01" for d in upd),
                                 "n_gold_trials": len(upd)}
    ph = metrics["pooled_excluding_phase"]
    metrics["headline_excluding_phase"] = (
        f"Excluding phase (purpose, molecule type, CADRO; {ph['n_cells']} trial-field cells), the model labels "
        f"{ph['coverage']:.0%} automatically with {ph['accuracy_on_accepted']:.0%} agreement with the expert report; "
        f"the remaining {ph['flagged_for_review']:.0%} are flagged for human review.")
    json.dump(metrics, open(res / "metrics.json", "w"), indent=2)

    # Disagreements: accepted (confident) labels that differ from gold.
    dis = []
    for _, r in df.iterrows():
        for f in FIELDS:
            g, p = r[f"gold_{f}"], r[f"pred_{f}"]
            if evaluable(g) and p != ABSTAIN and not gold_ok(g, p):
                dis.append({"nct_id": r.nct_id, "agent": r.agent, "field": f, "gold_label": g, "model_label": p,
                            "votes": r[f"votes_{f}"], "evidence_quote": r[f"evidence_{f}"]})
    dis_df = pd.DataFrame(dis, columns=["nct_id", "agent", "field", "gold_label", "model_label", "votes", "evidence_quote"])
    run = labels_path.stem.removeprefix("labels_")
    review = ROOT / "results/review" / f"{run}.csv"  # manual likely_cause annotations for this run
    if review.exists():
        rv = pd.read_csv(review, keep_default_na=False)[["nct_id", "field", "model_label", "likely_cause", "note"]]
        dis_df = dis_df.merge(rv, on=["nct_id", "field", "model_label"], how="left")
    dis_df.to_csv(res / "disagreements.csv", index=False)
    metrics["disagreements"] = {"n_confident_disagreements": len(dis_df),
                                "by_field": dis_df.field.value_counts().to_dict()}
    if "likely_cause" in dis_df:
        rev = dis_df[dis_df.likely_cause.fillna("") != ""]
        metrics["disagreements"]["n_manually_reviewed"] = len(rev)
        metrics["disagreements"]["reviewed_likely_cause"] = rev.likely_cause.value_counts().to_dict()
        lab = review
        n_lab = len(pd.read_csv(lab)) if lab.exists() else 0
        metrics["disagreements"]["review_rows_not_matched_in_this_run"] = n_lab - len(rev)
    json.dump(metrics, open(res / "metrics.json", "w"), indent=2)
    print(json.dumps({k: metrics[k] for k in ("headline_cadro", "headline_pooled", "trial_level")}, indent=1))
    for f in FIELDS:
        print(f, {k: v for k, v in metrics["fields"][f].items() if k != "coverage_accuracy_curve"})
    print("disagreements:", len(dis_df))


if __name__ == "__main__":
    main()
