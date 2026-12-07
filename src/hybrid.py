"""Carry-over baseline, retrieval few-shot hybrid, and the amyloid rule.

Strict temporal rule: to predict report year Y, only report years < Y are used (labels and mechanism text);
the year-Y report is used only for scoring.

* Known drug (w.r.t. report Y-1): one of the trial's registry intervention names / other names (placebos ignored)
  equals an agent name or alias in the Y-1 report, or the trial itself is listed in the Y-1 report. The year-Y
  report's agent column is never used for prediction.
* Carry-over: for a known drug, predict therapeutic purpose, molecule type and CADRO by majority over the matched
  Y-1 report rows (rows of the same trial first, if it was listed).
* Hybrid: carry-over for known drugs; for new drugs the LLM with prompt v5 (v4 + few-shot examples retrieved from
  the most similar mechanism text in reports < Y, + amyloid rule). Phase always comes from the model.
* Amyloid rule: an auto-accepted 'Amyloid beta' CADRO label is turned into ABSTAIN unless the drug description
  (intervention names/descriptions/other names + ChEMBL mechanism text) states an amyloid target.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("phase", "therapeutic_purpose", "molecule_type", "cadro")
CARRY_FIELDS = ("therapeutic_purpose", "molecule_type", "cadro")
ABSTAIN = "ABSTAIN"
STOP = {"placebo", "drug", "standardofcare", "usualcare", "control", "vehicle", "saline", "matchingplacebo"}
AMYLOID_RE = re.compile(r"amyloid|\bA[βß]|\babeta\b|\ba-?beta\b|beta-amyloid|β-amyloid", re.I)


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def aliases(name: str) -> set[str]:
    """Normalised aliases of an agent string: whole string plus pieces split on brackets, '+', ',', '/', ';', ' and '."""
    out = {norm(name)}
    for p in re.split(r"[()\[\]+,/;]| and | with ", name):
        out.add(norm(p))
    return {a for a in out if len(a) >= 4 and a not in STOP}


def registry_names(study: dict) -> set[str]:
    ivs = study["protocolSection"].get("armsInterventionsModule", {}).get("interventions", [])
    out: set[str] = set()
    for iv in ivs:
        for n in [iv.get("name", "")] + iv.get("otherNames", []):
            if "placebo" in n.lower():
                continue
            out |= aliases(n)
    return out


def drug_description(study: dict, chembl: dict) -> str:
    """Text that describes the investigational agent only (no eligibility, outcomes or title)."""
    nct = study["protocolSection"]["identificationModule"]["nctId"]
    ivs = study["protocolSection"].get("armsInterventionsModule", {}).get("interventions", [])
    parts = [" ".join([iv.get("name", ""), iv.get("description", ""), " ".join(iv.get("otherNames", []))])
             for iv in ivs if "placebo" not in iv.get("name", "").lower()]
    return "\n".join(parts + [chembl.get(nct, {}).get("text", "")])


def report_rows(years: list[int]) -> pd.DataFrame:
    frames = []
    for y in years:
        p = ROOT / f"data/gold/gold_{y}_agent_trial.csv"
        if p.exists():
            frames.append(pd.read_csv(p, keep_default_na=False).assign(year=y))
    return pd.concat(frames, ignore_index=True)


def majority(vals: list[str]) -> str | None:
    vals = [v for v in vals if v not in ("", "NA")]
    return Counter(vals).most_common(1)[0][0] if vals else None


def carry_over(study: dict, prev: pd.DataFrame) -> dict:
    """Known-drug match against the previous report and carried-over labels."""
    nct = study["protocolSection"]["identificationModule"]["nctId"]
    names = registry_names(study)
    hit = prev[prev.agent.map(lambda a: bool(aliases(a) & names))]
    same = prev[prev.nct_id == nct]
    how = "trial_and_name" if len(same) and len(hit) else "trial" if len(same) else "name" if len(hit) else None
    rows = same if len(same) else hit
    # the previous report leaving a field blank (e.g. molecule type of symptomatic agents) is carried over as NA
    labels = {f: majority(list(rows[f])) or "NA" for f in CARRY_FIELDS} if how else {f: None for f in CARRY_FIELDS}
    return {"known": how is not None, "how": how, "matched_agents": sorted(set(rows.agent)) if how else [], "labels": labels}


class Retriever:
    """TF-IDF retrieval of labelled agents from earlier reports by mechanism text."""

    def __init__(self, years: list[int]):
        from sklearn.feature_extraction.text import TfidfVectorizer
        rows = report_rows(years).sort_values("year")
        rows = rows[rows.mechanism_of_action.str.len() > 0]
        rows = rows.assign(key=rows.agent.map(norm)).drop_duplicates("key", keep="last")  # latest year per agent
        self.rows = rows.reset_index(drop=True)
        self.vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
        self.X = self.vec.fit_transform(self.rows.mechanism_of_action + " " + self.rows.agent)

    def examples(self, query: str, k: int = 6) -> str:
        sims = (self.X @ self.vec.transform([query]).T).toarray().ravel()
        lines = []
        for i in np.argsort(-sims)[:k]:
            r = self.rows.iloc[i]
            lines.append(f"- Agent: {r.agent} | Mechanism: {r.mechanism_of_action} | therapeutic_purpose: "
                         f"{r.therapeutic_purpose or 'NA'} | molecule_type: {r.molecule_type or 'NA'} | cadro: {r.cadro or 'NA'}"
                         f"  (report {r.year})")
        return "\n".join(lines)


def amyloid_rule(label: str | None, desc: str) -> str | None:
    if label == "Amyloid beta" and not AMYLOID_RE.search(desc):
        return ABSTAIN
    return label


def gold_ok(gold: str, pred: str | None) -> bool:
    if pred is None or pred == ABSTAIN:
        return False
    return pred in gold[6:].split(" | ") if gold.startswith("MULTI:") else pred == gold


def load_labels(path: Path) -> dict[str, dict]:
    return {json.loads(l)["nct_id"]: json.loads(l) for l in open(path)} if path.exists() else {}


def score(pred: pd.DataFrame, gold: pd.DataFrame, n_boot: int = 2000) -> dict:
    """Per-field + pooled-excluding-phase coverage / agreement on accepted, with trial bootstrap 95% CIs."""
    g = gold.set_index("nct_id")
    rows = []
    for _, r in pred.iterrows():
        for f in FIELDS:
            gv = g.loc[r.nct_id, f]
            if gv in ("", "NA"):
                continue
            p = r[f] if isinstance(r[f], str) else None  # pandas turns None into NaN
            rows.append({"nct_id": r.nct_id, "field": f, "accepted": p not in (None, ABSTAIN), "correct": gold_ok(gv, p)})
    d = pd.DataFrame(rows)
    out = {}
    rng = np.random.default_rng(0)
    ids = d.nct_id.unique() if len(d) else np.array([])
    for name, sub in [(f, d[d.field == f]) for f in FIELDS] + [("pooled_excluding_phase", d[d.field != "phase"])]:
        if sub.empty:
            out[name] = {"n": 0}
            continue
        acc = sub[sub.accepted]
        res = {"n": len(sub), "coverage": float(sub.accepted.mean()), "n_accepted": len(acc),
               "accuracy_on_accepted": float(acc.correct.mean()) if len(acc) else None,
               "accuracy_all_abstain_wrong": float(sub.correct.mean())}
        # vectorised trial bootstrap: per-trial counts, resampled trial indices
        t = sub.assign(c=sub.accepted & sub.correct).groupby("nct_id").agg(n=("accepted", "size"), a=("accepted", "sum"), c=("c", "sum"))
        t = t.reindex(ids, fill_value=0)
        idx = rng.integers(0, len(ids), (n_boot, len(ids)))
        N, A, C = (t[k].to_numpy()[idx].sum(1) for k in ("n", "a", "c"))
        covs = list(A / N)
        accs = list(C[A > 0] / A[A > 0])
        q = lambda x: [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))] if x else None
        res["coverage_95ci"], res["accuracy_on_accepted_95ci"] = q(covs), q(accs)
        out[name] = res
    return out


def workload(pred: pd.DataFrame, gold: pd.DataFrame) -> dict:
    """Expert field-checks = fields not auto-accepted (abstained), over all n x |fields| fields."""
    n = len(pred)
    checks = int(sum((pred[f].isna() | (pred[f] == ABSTAIN)).sum() for f in FIELDS))
    g = gold.set_index("nct_id").loc[pred.nct_id]
    acc = lambda v: isinstance(v, str) and v != ABSTAIN
    wrong = sum(acc(p) and gv not in ("", "NA") and not gold_ok(gv, p)
                for f in FIELDS for gv, p in zip(g[f], pred[f]))
    return {"n_trials": n, "n_fields_per_trial": len(FIELDS), "fields_total": n * len(FIELDS),
            "expert_field_checks": checks, "fraction_field_checks": checks / (n * len(FIELDS)) if n else None,
            "trials_needing_any_check": int((pred[list(FIELDS)].isna() | (pred[list(FIELDS)] == ABSTAIN)).any(axis=1).sum()),
            "auto_accepted_fields_disagreeing_with_report": wrong}


def setting(year: int):
    from label import load_snapshot
    studies = load_snapshot()
    chembl = json.loads((ROOT / "data/raw/chembl/mechanisms.json").read_text())
    gold = pd.read_csv(ROOT / f"data/gold/gold_{year}.csv", keep_default_na=False)
    prev = report_rows([year - 1])
    co = {n: carry_over(studies[n], prev) for n in gold.nct_id}
    return studies, chembl, gold, co


def write_new_ids(year: int) -> Path:
    _, _, gold, co = setting(year)
    p = ROOT / f"data/outputs/new_drug_ids_{year}.txt"
    p.write_text("\n".join(n for n in gold.nct_id if not co[n]["known"]) + "\n")
    return p


def model_pred(rec: dict | None, desc: dict, rule: str | None) -> dict:
    """rule: None, 'drug' (as specified: intervention text + ChEMBL) or 'sectionA' (variant: + title/summary)."""
    if rec is None:
        return {f: None for f in FIELDS}
    out = {f: rec["fields"][f]["label"] for f in FIELDS}
    if rule:
        out["cadro"] = amyloid_rule(out["cadro"], desc[rule])
    return out


def distribution(pred: pd.DataFrame, gold: pd.DataFrame) -> dict:
    """Predicted (auto-accepted) vs gold CADRO class counts. MULTI gold counted under each member, weighted 1/k."""
    gc: Counter = Counter()
    for v in gold.cadro:
        if v in ("", "NA"):
            continue
        parts = v[6:].split(" | ") if v.startswith("MULTI:") else [v]
        for p in parts:
            gc[p] += 1 / len(parts)
    pc = Counter(v for v in pred.cadro if isinstance(v, str) and v != ABSTAIN)
    pc[ABSTAIN] = int(sum(not isinstance(v, str) or v == ABSTAIN for v in pred.cadro))
    classes = sorted(set(gc) | set(pc), key=lambda c: (c == ABSTAIN, -gc.get(c, 0), c))
    return {c: {"gold": round(gc.get(c, 0), 2), "predicted": pc.get(c, 0)} for c in classes}


def evaluate_year(year: int) -> dict:
    studies, chembl, gold, co = setting(year)
    out = {"test_year": year, "known_reference_report": year - 1, "retrieval_reports": list(range(2023, year)),
           "n_trials": len(gold),
           "n_known": sum(c["known"] for c in co.values()),
           "known_by": dict(Counter(c["how"] for c in co.values() if c["known"])),
           # diagnostic only (uses the test report's agent column): drugs our registry match missed / over-matched
           "diagnostic_known_by_report_agent_name": None}
    prev_al = set().union(*[aliases(a) for a in report_rows([year - 1]).agent])
    cur = report_rows([year])
    rep_known = {n for n in gold.nct_id if set().union(*[aliases(a) for a in cur[cur.nct_id == n].agent]) & prev_al}
    ours = {n for n, c in co.items() if c["known"]}
    out["diagnostic_known_by_report_agent_name"] = {"n": len(rep_known), "ours_and_report": len(ours & rep_known),
                                                     "ours_only": len(ours - rep_known), "report_only": len(rep_known - ours)}
    from verify import record_sections
    desc = {n: {"drug": drug_description(studies[n], chembl),
                "sectionA": record_sections(studies[n])[0] + "\n" + chembl.get(n, {}).get("text", "")} for n in gold.nct_id}
    RULES = {"": None, "+amyloid_rule": "drug", "+amyloid_rule_sectionA": "sectionA"}
    known = [n for n in gold.nct_id if co[n]["known"]]
    new = [n for n in gold.nct_id if not co[n]["known"]]
    subsets = {"known": known, "new": new, "all": list(gold.nct_id)}

    runs = {"qwen2.5-7b_v2": "labels_qwen2.5-7b_v2.jsonl", "qwen2.5-7b_v4": "labels_qwen2.5-7b_v4.jsonl",
            "llama3.1-8b_v3": "labels_llama3.1-8b_v3.jsonl"}
    lab = {k: load_labels(ROOT / "data/outputs" / v) for k, v in runs.items()}
    v5 = load_labels(ROOT / f"data/outputs/labels_qwen2.5-7b_v5_t{year}.jsonl")
    primary = lab["qwen2.5-7b_v2"]

    setups: dict[str, dict[str, dict]] = {}
    # 1. carry-over baseline (no phase; new drugs get no prediction = abstain)
    setups["carry_over"] = {n: {"phase": None, **co[n]["labels"]} if co[n]["known"] else {f: None for f in FIELDS}
                            for n in gold.nct_id}
    # existing model runs, with and without the amyloid rule
    for k, L in lab.items():
        if all(n in L for n in gold.nct_id):
            for suf, rule in RULES.items():
                setups[k + suf] = {n: model_pred(L[n], desc[n], rule) for n in gold.nct_id}
    # 2. hybrid: carry-over (known) + v5 model (new); phase from primary run for known drugs
    if all(n in v5 for n in new):
        for suf, rule in RULES.items():
            h = {}
            for n in gold.nct_id:
                if co[n]["known"]:
                    h[n] = {"phase": primary[n]["fields"]["phase"]["label"], **co[n]["labels"]}
                else:
                    h[n] = model_pred(v5[n], desc[n], rule)
            setups["hybrid_v5" + suf] = h
        # ablation: carry-over + primary run (no few-shot) for new drugs
        for suf, rule in RULES.items():
            setups["carry_over+qwen_v2" + suf] = {
                n: ({"phase": primary[n]["fields"]["phase"]["label"], **co[n]["labels"]} if co[n]["known"]
                    else model_pred(primary[n], desc[n], rule)) for n in gold.nct_id}
    # amyloid-rule diagnostics (new-drug trials; model = prompt v5 and Qwen v2)
    gc = gold.set_index("nct_id").cadro
    is_am = lambda n: "Amyloid beta" in gc[n]  # noqa: E731
    diag = {"gold_amyloid_trials": sum(map(is_am, gold.nct_id)),
            "gold_amyloid_with_amyloid_term_in_drug_description": sum(bool(AMYLOID_RE.search(desc[n]["drug"])) for n in gold.nct_id if is_am(n)),
            "gold_amyloid_with_amyloid_term_in_sectionA_or_chembl": sum(bool(AMYLOID_RE.search(desc[n]["sectionA"])) for n in gold.nct_id if is_am(n)),
            "gold_non_amyloid_with_amyloid_term_in_sectionA_or_chembl": sum(bool(AMYLOID_RE.search(desc[n]["sectionA"])) for n in gold.nct_id if not is_am(n)),
            "new_drug_gold_amyloid": sum(map(is_am, new))}
    for k, L in (("qwen2.5-7b_v5", v5), ("qwen2.5-7b_v2", primary)):
        if all(n in L for n in new):
            pa = [n for n in new if L[n]["fields"]["cadro"]["label"] == "Amyloid beta"]
            kept = [n for n in pa if AMYLOID_RE.search(desc[n]["drug"])]
            diag[k] = {"new_drug_predicted_amyloid": len(pa), "correct": sum(map(is_am, pa)),
                       "kept_by_rule": len(kept), "kept_correct": sum(map(is_am, kept))}
    out["amyloid_rule_diagnostic"] = diag
    keep = ["carry_over", "qwen2.5-7b_v2", "carry_over+qwen_v2", "hybrid_v5", "hybrid_v5+amyloid_rule"]
    g = gold.set_index("nct_id")
    out["_per_trial"] = [{"year": year, "nct_id": n, "known": co[n]["known"], "known_by": co[n]["how"],
                          **{f"gold_{f}": g.loc[n, f] for f in FIELDS},
                          **{f"{s}__{f}": setups[s][n][f] for s in keep if s in setups for f in FIELDS}}
                         for n in gold.nct_id]
    out["setups"] = {}
    for name, P in setups.items():
        res = {}
        for s, ids in subsets.items():
            pdf = pd.DataFrame([{"nct_id": n, **P[n]} for n in ids])
            gsub = gold[gold.nct_id.isin(ids)]
            res[s] = {"n_trials": len(ids), "metrics": score(pdf, gsub), "workload": workload(pdf, gsub)}
        res["cadro_distribution_all"] = distribution(pd.DataFrame([{"nct_id": n, **P[n]} for n in gold.nct_id]), gold)
        out["setups"][name] = res
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-new-ids", type=int, default=None, help="write new-drug trial IDs for a test year")
    ap.add_argument("--years", default="2026,2025")
    args = ap.parse_args()
    if args.write_new_ids:
        print(write_new_ids(args.write_new_ids))
        return
    res = {str(y): evaluate_year(int(y)) for y in args.years.split(",")}
    (ROOT / "results").mkdir(exist_ok=True)
    pd.DataFrame([row for r in res.values() for row in r.pop("_per_trial")]).to_csv(
        ROOT / "results/hybrid_per_trial.csv", index=False)
    json.dump(res, open(ROOT / "results/hybrid.json", "w"), indent=1)
    for y, r in res.items():
        print(y, "known", r["n_known"], "/", r["n_trials"], r["known_by"], r["diagnostic_known_by_report_agent_name"])


if __name__ == "__main__":
    main()
