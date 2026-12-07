# AD-PipelineBot

**Reproducing the expert labels of the annual *Alzheimer's disease drug development pipeline* report from
ClinicalTrials.gov records, with open local LLMs, verified evidence quotes, abstention, and a strict
"only the past predicts the future" evaluation over four report years (2023–2026).**

![Expert workload](results/figures/workload.png)

*Left: share of all fields (4 per trial) that an expert must check. Right: share of all fields that were auto-accepted but
disagree with the report. Source: `results/metrics.json` → `hybrid.<year>.setups.*.all.workload`.*

![CADRO confusion on new drugs](results/figures/cadro_confusion_new_drugs.png)

*CADRO on new drugs in the clean years (2024+2025, hybrid with prompt v5). Rows are the report's label and columns the
model's auto-accepted label or ABSTAIN. Besides abstaining, the model's commonest failure is "Unknown Target",
including for 6 drugs the report files under Amyloid beta.*

## Summary

Each year the pipeline report labels every active AD trial: phase, therapeutic purpose, biologic vs small molecule, and
CADRO mechanism category. Most of a year's drugs were already in the previous report. This repo tests how much of the
curation can be automated, and where expert time is still needed.

**Main method: carry-over + LLM.**
- **Known drug** (its registry intervention name, or the trial itself, is in last year's report): copy last year's labels.
- **New drug:** an open 7B model (Qwen 2.5 7B, run locally) labels it. Every label must come with a quote that code
  verifies is verbatim in the trial record. When 3 of 4 samples don't agree on a label with a verified quote, the model abstains and the field goes to an expert.
- Year *Y* is predicted only from reports before *Y*.

**Headline: the two clean test years, 2024 and 2025.**
- **Known drugs are labelled at about expert level by carry-over.**
  - Agreement with the report on purpose, molecule type and CADRO combined: **97% [95–99] in 2024 and 94% [91–97] in 2025**.
  - CADRO alone: 96% [93–99] and 93% [89–97].
  - For comparison, the report agrees with its own previous edition on CADRO 92.5–98% of the time.
  - Known drugs are most trials: 139 of 164 in 2024 and 132 of 182 in 2025.
- **The model narrows expert work to about 6% of fields or less.**
  - With carry-over + Qwen, an expert has to check **2–3% of all fields in 2024 and 4–6% in 2025**.
  - Qwen alone needs 14%; reviewing everything is 100%.
  - Overall agreement on the accepted labels is 93–94% (2024) and 89–90% (2025).
- **This is not a guarantee.** Auto-accepted fields that disagree with the report: 26–30 in 2024 (4–5% of fields), 47–50 in 2025 (6–7%),
  and 50–57 in 2026. These are labels nobody is told to check. Some are judgement calls on which even the report's editions differ.
- **CADRO for new drugs is the open problem.** On accepted labels, agreement for new drugs is **27–47%** across the
  years and the two model variants, far below carry-over and the experts.
- **Two additions are not significant or mixed.**
  - **Few-shot examples:** prior-year drugs with similar mechanisms are put in the prompt (prompt v5). It moved new-drug CADRO agreement from
    39% → 47% (2024), 46% → 30% (2025) and 27% → 36% (2026). Every confidence interval overlaps.
  - **"Amyloid only if stated" rule:** it removed false Amyloid labels in 2026, but removed correct ones in 2025.

**2026 is reported but is not a clean test for v5 or the amyloid rule.** The 2026 report was labelled once with
prompts frozen beforehand (v2–v4). Prompt v5 and the amyloid rule were written after those 2026 results had been seen, so
2026 numbers for them are marked *seen*. For the carry-over + Qwen v2 method, 2026 is clean: **88% agreement at 93% coverage, 5% of fields to check**.

## Results

All numbers below are printed from `results/metrics.json` by `python src/report_table.py --hybrid` and
`python src/report_table.py --models`. Cells read *coverage / agreement on accepted labels*. Brackets are 95% bootstrap
CIs over trials. "Pooled" means purpose + molecule type + CADRO. Phase agreement is 96–100% everywhere, because the registry states it.

### 1. Carry-over + LLM (main method)

**What counts as "known".** One of the trial's registry intervention names or other names (placebos ignored) equals an
agent name or alias in report *Y−1*, or the trial is listed in report *Y−1*. The test report's own agent column is never
used to predict. A diagnostic that does use it agrees on most trials. For 2026, both methods call 129 trials known; 16 are
known only by our match and 6 only by the report's names (`hybrid.<year>.diagnostic_known_by_report_agent_name`).

**Carry-over** copies purpose, molecule type and CADRO by majority over the matched rows of report *Y−1*. Rows of
the same trial are used first when it was listed. Phase always comes from the model. **Hybrid** = carry-over for known drugs + the
model for new drugs: either Qwen v2, or Qwen v5, which adds few-shot examples retrieved only from reports before *Y*.

| Year | Setup | Known drugs: pooled [CI] | New drugs: pooled [CI] | New drugs: CADRO [CI] | All trials: pooled [CI] | Expert field-checks |
|---|---|---|---|---|---|---|
| **2024** (139 known / 25 new) | Qwen v2 alone | 80% / 74% [70–79] | 85% / 67% [55–79] | 72% / 39% [18–62] | 81% / 73% [69–77] | 92 / 656 (14%) |
| | **Carry-over + Qwen v2** | 100% / 97% [95–99] | 85% / 67% [55–79] | 72% / 39% [18–62] | 98% / 93% [90–96] | **11 / 656 (2%)** |
| | **Carry-over + Qwen v5** | 100% / 97% [95–99] | 76% / 73% [59–85] | 76% / 47% [25–71] | 96% / 94% [92–97] | **17 / 656 (3%)** |
| **2025** (132 known / 50 new) | Qwen v2 alone | 82% / 75% [69–79] | 79% / 72% [63–80] | 60% / 46% [28–65] | 81% / 74% [69–78] | 100 / 728 (14%) |
| | **Carry-over + Qwen v2** | 100% / 94% [91–97] | 79% / 72% [63–80] | 60% / 46% [28–65] | 94% / 89% [86–92] | **31 / 728 (4%)** |
| | **Carry-over + Qwen v5** | 100% / 94% [91–97] | 68% / 70% [62–79] | 49% / 30% [12–50] | 92% / 90% [86–92] | **46 / 728 (6%)** |
| 2026 (145 known / 47 new) | Qwen v2 alone | 80% / 77% [73–82] | 71% / 66% [57–75] | 55% / 27% [10–45] | 78% / 75% [71–79] | 123 / 768 (16%) |
| | Carry-over + Qwen v2 | 100% / 93% [90–96] | 71% / 66% [57–75] | 55% / 27% [10–45] | 93% / 88% [85–91] | 39 / 768 (5%) |
| | Carry-over + Qwen v5 *(seen)* | 100% / 93% [90–96] | 70% / 74% [64–83] | 53% / 36% [17–56] | 93% / 89% [86–93] | 45 / 768 (6%) |

Notes:
- **2024 is the cleanest year.** 2025 was the development set for prompt v2 (its purpose-label gloss was written after
  seeing 2025 results), so the 2025 Qwen v2 rows are somewhat optimistic. Carry-over involves no model and no tuning.
- **Carry-over alone** labels nothing for new drugs. It covers 85% (2024), 74% (2025) and 76% (2026) of the pooled fields.
- **Per-field detail.** On the clean years, carry-over's purpose / molecule type agreement on known drugs is 98% / 98% (2024)
  and 96% / 93% (2025). For new drugs, purpose and molecule type are not the problem: 77–93% agreement on accepted labels. CADRO is.

**Workload** (`hybrid.<year>.setups.<setup>.all.workload`). The schema has **4 fields per trial** (phase, purpose,
molecule type, CADRO), so the denominator is 4 × n.

| Year | Setup | Fields needing an expert check | Trials needing any check | Auto-accepted fields disagreeing with the report |
|---|---|---|---|---|
| 2024 | Qwen v2 alone | 92 / 656 (14%) | 80 / 164 | 99 (15%) |
| 2024 | Carry-over + Qwen v2 | 11 / 656 (2%) | 10 / 164 | 30 (5%) |
| 2024 | Carry-over + Qwen v5 | 17 / 656 (3%) | 14 / 164 | 26 (4%) |
| 2025 | Qwen v2 alone | 100 / 728 (14%) | 84 / 182 | 104 (14%) |
| 2025 | Carry-over + Qwen v2 | 31 / 728 (4%) | 26 / 182 | 50 (7%) |
| 2025 | Carry-over + Qwen v5 | 46 / 728 (6%) | 31 / 182 | 47 (6%) |
| 2026 | Qwen v2 alone | 123 / 768 (16%) | 97 / 192 | 101 (13%) |
| 2026 | Carry-over + Qwen v2 | 39 / 768 (5%) | 28 / 192 | 57 (7%) |
| 2026 | Carry-over + Qwen v5 *(seen)* | 45 / 768 (6%) | 32 / 192 | 50 (7%) |

The last column is the residual risk of this workflow. Those labels are accepted without review, and the share is comparable to
the experts' own year-to-year label changes (see §6).

### 2. Few-shot retrieval (prompt v5): not significant

For each new drug, the six most similar agents from earlier reports are retrieved by TF-IDF over the report's
mechanism-of-action text, using the drug's registry description plus its ChEMBL mechanism as the query. They are shown as calibration
examples in a separate prompt section the model may not quote. v5 was run once per year, with no tuning.

| New drugs | Qwen v2: CADRO [CI] | Qwen v5: CADRO [CI] | Qwen v2: pooled [CI] | Qwen v5: pooled [CI] |
|---|---|---|---|---|
| 2024 (25) | 72% / 39% [18–62] | 76% / 47% [25–71] | 85% / 67% [55–79] | 76% / 73% [59–85] |
| 2025 (50) | 60% / 46% [28–65] | 49% / 30% [12–50] | 79% / 72% [63–80] | 68% / 70% [62–79] |
| 2026 (47) *(seen)* | 55% / 27% [10–45] | 53% / 36% [17–56] | 71% / 66% [57–75] | 70% / 74% [64–83] |

The change goes in different directions in different years, and every interval overlaps. With 25–50 new drugs per year this
experiment cannot detect a gain of the size observed. v5 also needs slightly more expert checks than v2 (table above).

### 3. Amyloid rule: mixed

The rule: turn an auto-accepted *Amyloid beta* CADRO label into ABSTAIN unless the drug's own description (intervention names,
descriptions and other names, plus the ChEMBL mechanism) states an amyloid target. It was motivated by Qwen v2
over-predicting Amyloid beta in the CADRO confusion matrix of the 2024 + 2026 held-out trials
([`results/figures/cadro_confusion.png`](results/figures/cadro_confusion.png)). So it was designed after seeing part of 2024 as well as 2026.

From `hybrid.<year>.amyloid_rule_diagnostic`, for new drugs with prompt v5:

| Year | Report: new-drug Amyloid trials | v5 predicted Amyloid (correct) | Kept by the rule (correct) | New-drug CADRO without → with rule |
|---|---|---|---|---|
| 2024 | 5 | 2 (2) | 1 (1) | 47% → 44% |
| 2025 | 10 | 2 (2) | 0 (0) | 30% → 24% |
| 2026 *(seen)* | 2 | 5 (1) | 2 (1) | 36% → 41% |

As specified, the rule is too strict for registry text. Only 10 of the 34 Amyloid-labelled trials in 2026 mention
amyloid in the drug description (11 of 39 in 2025, 15 of 30 in 2024), because antibody arms are often described only by dose and
route. Extending the check to the title and summary finds 22 of 34. But it then also fires on 31 non-amyloid trials,
through phrases like "amyloid-positive participants". The rule fixes false positives in one year and removes true positives in another.

<details><summary>CADRO class distribution, 2026 (report vs auto-accepted predictions)</summary>

| CADRO class | Report | Qwen v2 | Hybrid v5 | Hybrid v5 + amyloid rule |
|---|---|---|---|---|
| Neurotransmitter Receptors | 51 | 10 | 40 | 40 |
| Inflammation | 34 | 15 | 26 | 26 |
| Amyloid beta | 33.5 | 32 | 39 | 36 |
| Tau | 16.5 | 14 | 14 | 14 |
| Multi-target | 11 | 2 | 6 | 6 |
| Synaptic Plasticity/Neuroprotection | 8 | 0 | 7 | 7 |
| Metabolism and Bioenergetics | 7 | 1 | 7 | 7 |
| Growth Factors and Hormones | 5 | 0 | 4 | 4 |
| Oxidative Stress | 4 | 1 | 2 | 2 |
| Proteostasis/Proteinopathies | 4 | 7 | 4 | 4 |
| Epigenetic Regulators | 3 | 1 | 0 | 0 |
| Vasculature | 3 | 0 | 3 | 3 |
| Circadian Rhythm | 2 | 0 | 1 | 1 |
| Gut-Brain Axis | 2 | 0 | 2 | 2 |
| APOE, Lipids and Lipoprotein Receptors | 2 | 1 | 1 | 1 |
| Neurogenesis | 1 | 15 | 2 | 2 |
| Cell Death | 1 | 2 | 0 | 0 |
| Unknown Target | 0 | 13 | 8 | 8 |
| Other | 0 | 2 | 1 | 1 |
| NA | 0 | 0 | 3 | 3 |
| ABSTAIN | 0 | 76 | 22 | 25 |

A trial with two report classes counts ½ toward each, hence the .5 values. With the hybrid, the predicted distribution gets much closer to the
report's than Qwen v2 alone. That improvement comes from carry-over, not the rule.
</details>

### 4. LLM-only setups (no carry-over)

Evaluated on the 2025 development report, the 44 trials only in the 2024 report, and the 64 trials of the 2026 report
not in the 2025 report. 2026 is untouched for prompts v2–v4, which were frozen at git tag `prompts-frozen` before the 2026 tables
were parsed.

| Setup | Set | Coverage | Agreement [CI] | CADRO [CI] | Purpose agr. | Molecule agr. | Trials needing review |
|---|---|---|---|---|---|---|---|
| Qwen 2.5 7B, prompt v2 | 2024 held-out (44) | 76% | 73% [66–80] | 45% / 35% [15–57] | 76% | 94% | 59% |
| | 2025 dev (182) | 81% | 74% [70–78] | 65% / 44% [34–53] | 84% | 90% | 46% |
| | 2026 test (64) | 70% | 70% [62–78] | 53% / 32% [17–50] | 85% | 85% | 59% |
| Llama 3.1 8B, prompt v3 | 2024 held-out (44) | 63% | 76% [67–85] | 36% / 50% [25–75] | 72% | 91% | 73% |
| | 2025 dev (182) | 63% | 79% [74–83] | 44% / 62% [51–72] | 86% | 83% | 73% |
| | 2026 test (64) | 63% | 80% [74–87] | 41% / 42% [24–62] | 93% | 92% | 67% |
| Qwen 2.5 7B, prompt v4 (+ChEMBL) | 2024 held-out (44) | 68% | 71% [62–80] | 45% / 45% [24–67] | 66% | 91% | 68% |
| | 2025 dev (182) | 72% | 75% [70–79] | 51% / 47% [37–58] | 81% | 88% | 60% |
| | 2026 test (64) | 67% | 71% [63–79] | 52% / 48% [32–66] | 85% | 76% | 66% |
| Agreement gate (Llama v3 ∧ Qwen v2) | 2024 held-out (44) | 47% | 86% [78–94] | 9% / 75% [0–100] | 77% | 96% | 91% |
| | 2025 dev (182) | 43% | 91% [87–95] | 22% / 74% [60–88] | 92% | 99% | 92% |
| | 2026 test (64) | 43% | 89% [81–96] | 14% / 56% [20–89] | 92% | 96% | 92% |
| Llama 3.1 8B, prompt v2 | 2024 held-out (44) | 67% | 55% [45–66] | 57% / 24% [8–42] | 58% | 78% | 66% |
| | 2025 dev (182) | 68% | 66% [60–71] | 60% / 48% [39–58] | 68% | 80% | 65% |
| Llama 3.1 8B, prompt v1 | 2025 dev (182) | 65% | 54% [49–59] | 56% / 44% [35–54] | 36% | 78% | 70% |

![Model comparison](results/figures/comparison.png)

- **Agreement gate.** A field is accepted only if Llama v3 and Qwen v2 both accept the same label. Agreement is the highest
  of any LLM-only setup, 86–91%, but on only 43–47% of fields, and 91–92% of trials still need some review.
- **Abstention helps most where the model is weakest.** Qwen v2 on 2025 CADRO: 44% agreement on accepted labels vs 33%
  when the same model labels every trial (`primary.fields.cadro`).
- **Prompt v3** (section-aware evidence; mechanism quotes must come from the drug description, not eligibility text) raised Llama's held-out
  agreement from 55% to 76% vs v2. The rise also holds without abstention, and accepted labels whose only evidence
  is the drug's name fell from 9% (v2) to 7% (v3) on 2025.

### 5. ChEMBL mechanism lookup (prompt v4)

`src/mechanism.py` looks up each trial's registry drug names in the ChEMBL API by exact synonym or preferred name
(cached in `data/raw/chembl/`). 181 of 345 trials match a molecule and 107 have an annotated mechanism. Prompt v4 adds that
record as an extra section the model may quote. Same model, CADRO (`chembl_ablation_cadro`):

| Set | Trials with a ChEMBL mechanism | Qwen v2 | Qwen v3 (no ChEMBL) | Qwen v4 (+ChEMBL) |
|---|---|---|---|---|
| 2024 held-out (44) | 15 | 45% / 35% [15–57] | 39% / 53% [29–76] | 45% / 45% [24–67] |
| 2026 test (64) | 18 | 53% / 32% [17–50] | 33% / 33% [14–55] | 52% / 48% [32–66] |

ChEMBL raised coverage on 2026 (33% → 52%) at similar or better agreement, but not on 2024. The intervals overlap, so this is not a
significant gain. Only about a third of held-out trials have a ChEMBL mechanism at all.

### 6. Expert ceiling: how consistent the report is with itself

For trials listed in two consecutive editions, the report gives the same label (`expert_consistency_all_pairs`):

| Editions | Trials in both | Phase | Purpose | Molecule type | CADRO |
|---|---|---|---|---|---|
| 2023 ↔ 2024 | 128 | 98% | 99% | 100% | 98% |
| 2024 ↔ 2025 | 120 | 99% | 96% | 94% | 92.5% |
| 2025 ↔ 2026 | 128 | 100% | 94% | 96% | 96% |

Carry-over's agreement on known drugs (93–96% for CADRO) is within this range. That is expected, since it is the same comparison
generalised to drugs rather than trials. CADRO boundaries are sometimes judgement calls: sirolimus, for example, moved from
*Proteostasis/Proteinopathies* (2024) to *Vasculature* (2025).

### 7. Conformal risk control: an honest negative

Learn-then-Test (fixed-sequence, one-sided Clopper–Pearson), calibrated on the 182 trials of 2025, picks a per-field acceptance
threshold so that agreement on auto-accepted labels is ≥90% with 90% confidence (`conformal`).

| Setup | Fields that can be certified | 2026 test (64): molecule type | 2026 all (192): pooled | Trials needing review, 2026 |
|---|---|---|---|---|
| Qwen v2 | phase, molecule type | 60% / 88% | 19% / 93% | 192 / 192 |
| Llama v3 | phase | – | – | 192 / 192 |
| Qwen v4 | phase | – | – | 192 / 192 |
| Agreement gate | phase, molecule type | 86% / 92% | 20% / 94% | 192 / 192 |

**Purpose and CADRO cannot be certified** at this level with 182 calibration trials. No threshold passes the
test, so under the guarantee every trial still needs review. This is the formal counterpart of the
statement above that the hybrid's 2–6% workload is *not* a guarantee.

### 8. Where confident disagreements come from

Qwen v2's 104 accepted labels that differ from the 2025 report split into CADRO 66, purpose 26 and molecule type 12. The 20 most confident were reviewed by hand
([`results/review/qwen2.5-7b_v2.csv`](results/review/qwen2.5-7b_v2.csv)):

| Likely cause | Qwen 2.5 7B (20 reviewed) | Llama 3.1 8B v2 (22 reviewed) |
|---|---|---|
| ambiguous definition | 10 | 5 |
| model error | 6 | 14 |
| mechanism not stated in registry record | 4 | 2 |
| registry changed after report date (possible) | 0 | 1 |
| possible report inconsistency | 0 | 0 |

Example: a GnRH agonist whose own registry record states an anti-inflammatory rationale (report: *Growth Factors and
Hormones*; model: *Inflammation*). The report's curators also use literature and sponsor information the model does not
see. All causes are one reviewer's hypotheses.

### 9. Secondary task: which trials are in the pipeline?

Applying the report's stated inclusion rules to the December 2026 snapshot selects 192 trials. The rules are Phase 1–3, drug or biologic, and active on 2025-01-01, approximated
with registration and primary-completion dates. 134 of the 192 are in the 2025 report (precision 0.70,
recall 0.74; [`results/inclusion.json`](results/inclusion.json)). The rule was not tuned to the gold set.

### Development history (disclosed)

- **v1 → v2:** the purpose labels were glossed after seeing 2025 results, so 2025 is the development set.
- **v3** (section-aware evidence) and **v4** (+ChEMBL) were designed on 2025 only. They were frozen at tag `prompts-frozen`
  before the 2026 and 2023 tables were parsed, and run once.
- **A run mix-up, disclosed:** a run started as "Llama v4" silently used the config's default model (Qwen). It was kept as Qwen v4,
  and every label command now names its model explicitly (`data/outputs/run_llama_v4.log`).
- **v5** (few-shot retrieval) and the **amyloid rule** were written after the 2026 results of v2–v4 had been seen. Each was run
  once and not tuned. 2024 and 2025 are their clean test years.
- **2023** was not labelled by the models, to save compute. It serves as an expert-consistency year and as a retrieval source.

## How it works

```
ClinicalTrials.gov API v2 ──► dated snapshot (data/raw/2026-12-06, 345 records)    report tables 2023–2026 (docx / JATS)
            │                         ChEMBL API ──► data/raw/chembl/ (cached)              │
            │                                                                   build_gold.py ──► gold_<year>.csv
   label.py: Qwen 2.5 7B / Llama 3.1 8B via Ollama; 4 samples (T=0 + 3×T=0.7,              │
   fixed seeds); JSON constrained to allowed labels; {evidence_quote, rationale, label}     │
            │                                                                               │
   verify.py: quote must be a verbatim substring of the drug description (or ChEMBL);       │
   accept iff ≥3/4 verified votes agree, else ABSTAIN → expert                              │
            │                                                                               │
   hybrid.py: known drug in report Y−1? → carry over its labels; else LLM ◄── report rows < Y (few-shot)
            └────► evaluate.py · gate.py · conformal.py · compare.py ──► results/metrics.json
```

- **No answer leakage.** `label.py` reads only the `nct_id` column of gold files. Few-shot examples and carry-over use only
  reports from earlier years (tested in `tests/test_hybrid.py`).
- **Pretraining contamination.** Llama 3.1's cutoff (Dec 2023) predates the 2024–2026 reports. Qwen 2.5 (Sept 2024) could
  have seen the 2024 report, but not 2025 or 2026. Both may know older reports.
- **Gold sets** match the papers' counts exactly: 2023 has 187 trials / 141 agents, 2024 has 164 / 127, 2025 has 182 / 138, and 2026 has 192 / 158. All 18
  manual normalisations are logged in [`data/gold/README.md`](data/gold/README.md).
- **Reproducible.** Every LLM call is cached by sha256(model, system prompt, prompt, options, output schema). The cache, the
  registry snapshot and the ChEMBL responses are committed.

## How to reproduce

```bash
make env          # Python 3.11+ venv from requirements.txt
make gold-source  # download the four reports (Europe PMC, open access; not redistributed here)
make all          # gold sets → labels (cache) → metrics → gate → conformal → hybrid → comparison → figures → tests
```

After `make gold-source`, `make all` runs offline from the committed snapshot and caches, needs no GPU, and
reproduces `results/metrics.json` exactly from a fresh clone. It also writes the per-trial files (`per_trial.csv`,
`disagreements.csv`, `hybrid_per_trial.csv`), which contain report labels and are therefore not committed. To recompute labels: delete `data/outputs/llm_cache/`, `ollama pull qwen2.5:7b llama3.1:8b`, set
`OLLAMA_NUM_PARALLEL=4`, then `make label-all label-v5`. Hardware used: Apple M6, 16 GB RAM. Measured examples: 42 min for Qwen v2 on 226
trials, 60 min for Llama v3 on 226 trials. Parallel GPU batching is not bit-exact, so regenerated labels can differ slightly.

```
src/      fetch_trials build_gold schema label verify mechanism evaluate gate conformal hybrid compare figures report_table inclusion
data/     raw/<date>/ (snapshot) raw/chembl/  gold/ (schema, build notes; gold CSVs are built locally)  outputs/ (labels per run, LLM cache)
results/  metrics.json  hybrid.json  conformal.json  summary.json  review/  runs/  figures/
tests/    test_verify.py  test_schema.py  test_hybrid.py   (15 tests)
```

## Limitations

- **The workload figure is not a guarantee.** 4–7% of all fields are auto-accepted yet disagree with the report, and
  conformal risk control cannot certify purpose or CADRO at 90%/90%.
- **Carry-over assumes labels are stable.** It inherits last year's label even when the curators re-categorise a drug
  (up to 7.5% of CADRO labels change between editions), and an error in one year propagates to the next.
- **Small new-drug sets** (25–50 per year) give wide CIs. The few-shot and amyloid-rule results are not conclusive either way.
- **CADRO for new drugs** (27–47% agreement on accepted labels) is far below the expert ceiling, partly because the
  curators use sources beyond the registry.
- **Registry drift.** Records are taken from a December 2026 snapshot, not as they stood on each report's index date.
  ClinicalTrials.gov's version-history endpoint refuses automated clients, so history was not retrieved.
- **Not evaluated:** repurposed status (given only in aggregate) and the specific neuropsychiatric target.

## Next steps

1. **Better evidence for new drugs:** linked PubMed abstracts and sponsor pipeline pages, with the same verbatim-quote check.
   This is where CADRO fails.
2. **More years** (2020–2022) to grow the new-drug test set beyond ~120 trials and tighten the CIs.
3. **Larger open models** on the same cache and evaluation, to see how much of the CADRO gap is model size.
4. **A reviewer workflow:** show the expert the carry-over label next to the registry text, and log their decisions as a growing gold set.

## Sources and licence

- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Cheng F. Alzheimer's disease drug development pipeline: 2023.
  *Alzheimer's Dement (N Y)*. 2023;9(2):e12385. doi:10.1002/trc2.12385 (open access, CC BY-NC 4.0).
- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Cheng F. Alzheimer's disease drug development pipeline: 2024.
  *Alzheimer's Dement (N Y)*. 2024;10(2):e12465. PMID 38659717 (open access, CC BY-NC-ND 4.0).
- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Leisgang-Osse AM, Cheng F. Alzheimer's disease drug development
  pipeline: 2025. *Alzheimer's Dement (N Y)*. 2025;11:e70098. doi:10.1002/trc2.70098 (open access, CC BY-NC-ND 4.0).
- Cummings JL, Zhou Y, Yang Y, Zhong K, Fonseca J, Osse AL, Cheng F. Alzheimer's disease drug development pipeline: 2026.
  *Alzheimer's Dement (N Y)*. 2026;12(2):e70251. doi:10.1002/trc2.70251 (open access, CC BY-NC-ND 4.0).
- ClinicalTrials.gov API v2 (snapshot 2026-12-06) and the ChEMBL web services (EMBL-EBI, CC BY-SA 3.0).
- **Report data are not redistributed.** None of the four reports is CC BY (2023: CC BY-NC; 2024–2026: CC BY-NC-ND), so
  this repository contains no gold labels: no report tables, no per-trial copies of their labels, and no retrieved
  few-shot examples. `make gold-source gold` downloads the open-access articles from Europe PMC and rebuilds the gold sets
  locally (`src/build_gold.py`; every parsing decision is documented in [`data/gold/README.md`](data/gold/README.md)).
  Committed results contain only aggregate metrics, model outputs and NCT IDs.
- The registry snapshot keeps the fields the pipeline uses; site contact blocks were removed and e-mail addresses redacted.
- Code: MIT licence ([LICENSE](LICENSE)).
