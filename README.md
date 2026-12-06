# AD-PipelineBot

**Open, local LLMs that try to reproduce the expert labels of the annual *Alzheimer's disease drug development pipeline*
report from ClinicalTrials.gov records. Every label comes with a verified quote, the model abstains when it is unsure,
and it is tested on a held-out report year.**

## Summary

Two open models run locally on a 16 GB laptop: Qwen 2.5 7B (primary) and Llama 3.1 8B (comparison). Each labels the
phase, therapeutic purpose, biologic vs small molecule, and CADRO mechanism category of every trial in the 2025
pipeline report (182 trials). They are then tested on the **44 trials that appear only in the 2024 report**, a held-out
set that was not used while developing the prompts.

Each label needs a quote that code verifies is a verbatim substring of the trial record. A label is accepted only when
at least 3 of 4 samples agree on it with a verified quote; otherwise the field is flagged for human review.

**On the held-out 2024 trials, Qwen 2.5 7B labels 76% of the non-trivial fields (purpose, molecule type, CADRO)
automatically with 73% agreement with the expert report (95% CI 66–80%); the remaining 24% are flagged for human review.**
On the 2025 report the figures are 81% coverage and 74% agreement.

A section-aware prompt (v3) was frozen before the held-out evaluation. It keeps eligibility and outcome text apart from
the drug description, and mechanism quotes must come from the drug description. With it, Llama 3.1 8B reaches **76% agreement
(95% CI 67–85%) at 63% coverage** on the held-out trials, up from 55% with prompt v2. Held-out CADRO agreement rises from
24% to 50%.

Purpose and molecule type are largely solved: 72–94% agreement on accepted labels for the two best configurations (Qwen v2, Llama v3). **CADRO mechanism category is not
solved:** 35–62% agreement on accepted labels, depending on model and set, against 92.5% consistency between the
experts' own 2024 and 2025 labels for the same trials. In a manual review of Qwen's 20 most confident CADRO
disagreements, 10 were ambiguous category boundaries rather than clear model errors.

![Model comparison](results/figures/comparison.png)

*Bars: agreement with the report on labels the model accepted (95% bootstrap CI over trials). The coverage printed in each bar
is the share of labels accepted automatically. Dashed line: how often the report's 2024 and 2025 editions give the
same CADRO label to the same trial (n=120).*

## Results

### Models × evaluation sets (`results/summary.json`)

| Run | Set | Coverage (purpose+mol.+CADRO) | Agreement [95% CI] | CADRO coverage | CADRO agreement [95% CI] | Purpose agreement | Molecule agreement |
|---|---|---|---|---|---|---|---|
| **Qwen 2.5 7B, prompt v2** | **2024 held-out (44)** | **76%** | **73% [66–80%]** | 45% | 35% [15–57%] | 76% | 94% |
| Qwen 2.5 7B, prompt v2 | 2025 dev (182) | 81% | 74% [70–78%] | 65% | 44% [34–53%] | 84% | 90% |
| **Llama 3.1 8B, prompt v3** | **2024 held-out (44)** | **63%** | **76% [67–85%]** | 36% | 50% [25–75%] | 72% | 91% |
| Llama 3.1 8B, prompt v3 | 2025 dev (182) | 63% | 79% [74–83%] | 44% | 62% [51–72%] | 86% | 83% |
| Llama 3.1 8B, prompt v2 | 2024 held-out (44) | 67% | 55% [45–66%] | 57% | 24% [8–42%] | 58% | 78% |
| Llama 3.1 8B, prompt v2 | 2025 dev (182) | 68% | 66% [60–71%] | 60% | 48% [39–58%] | 68% | 80% |
| Llama 3.1 8B, prompt v1 | 2025 dev (182) | 65% | 54% [49–59%] | 56% | 44% [35–54%] | 36% | 78% |

Agreement is measured on accepted labels only. Phase is omitted from the pooled columns: its agreement is 98–100% for every run, because the registry
states it directly. The two best configurations sit at different operating points: Qwen v2 labels more (higher coverage), while
Llama v3 is right more often when it does label. Running Qwen with prompt v3 is the obvious next run.

### Primary run in detail: Qwen 2.5 7B on the 2025 report (`results/metrics.json`)

| Field | n | Coverage | Agreement on accepted | Agreement, all (abstain = wrong) | LLM, no abstention | Keyword rules | Majority class |
|---|---|---|---|---|---|---|---|
| Phase | 182 | 99% | 100% | 99% | 100% | – | 47% |
| Therapeutic purpose | 179 | 89% | 84% | 75% | 82% | 59% | 72% |
| Biologic vs small molecule | 131 | 92% | 90% | 83% | 90% | – | 55% |
| CADRO category | 179 | 65% | 44% | 28% | 33% | 34% | 23% |

- **Abstention helps where the model is weakest.** For CADRO, agreement on accepted labels is 44%, against 33% for the
  same model labelling every trial (on held-out: 35% vs 25%). For easy fields, abstention changes little.
- **Evidence:** 93% of the 2,912 per-field samples gave a quote that is an exact substring of the record.
- **CADRO macro-F1** (15 classes): 0.21 with abstention (abstentions count as wrong), 0.27 without abstention, and 0.17
  for keyword rules.
- **Weak spot on held-out purpose:** 76% agreement there is slightly *below* the majority-class baseline (80%; the
  held-out set is 80% DTT).
- **Coverage–agreement trade-off:** [`results/figures/coverage_accuracy.png`](results/figures/coverage_accuracy.png).

### A ceiling from the experts themselves

For the 120 trials listed in both the 2024 and 2025 reports, the two editions agree on phase 99%, purpose 96%, molecule
type 94% and CADRO **92.5%** of the time. For example, sirolimus is *Proteostasis/Proteinopathies* in 2024 and *Vasculature* in 2025.
Some CADRO boundaries are judgement calls even for the curators, so 100% agreement is not a meaningful target.

### Where confident disagreements come from

Qwen's 104 accepted labels that differ from the report break down as CADRO 66, purpose 26 and molecule type 12. The 20 most confident were reviewed by hand
([`results/review/qwen2.5-7b_v2.csv`](results/review/qwen2.5-7b_v2.csv); merged into [`results/disagreements.csv`](results/disagreements.csv)):

| Likely cause | Qwen 2.5 7B (20 reviewed) | Llama 3.1 8B (22 reviewed) |
|---|---|---|
| ambiguous definition | 10 | 5 |
| model error | 6 | 14 |
| mechanism not stated in registry record | 4 | 2 |
| registry changed after report date (possible) | 0 | 1 |
| possible report inconsistency | 0 | 0 |

Examples of *ambiguous definition* include a GnRH agonist whose own registry record states an anti-inflammatory rationale
(report: *Growth Factors and Hormones*; model: *Inflammation*), and probiotics described in the record as reducing
neuroinflammation (report: *Gut-Brain Axis*). The main *model error* is quoting eligibility biomarkers (e.g. "amyloid
positivity by PET") as if they were the drug's target. A fifth cause, "mechanism not stated in registry record", was added
because the report's curators also use literature and sponsor information that the model does not see. All causes are
one reviewer's hypotheses, not findings.

### Development history (disclosed)

- **v1 → v2.** Prompt v1 listed the label "DTT" without expanding it, and Llama labelled most DTT trials as
  *Cognitive enhancement* (purpose agreement 36%). v2 adds one paragraph glossing the three purpose labels with the
  report's own definitions. This change was made after seeing 2025 results, which is why the 2025 report is called the
  **development set**. The 2024 tables were parsed only after v2 was frozen.
- **v3** (section-aware evidence) was designed after reviewing v2's errors on 2025, and frozen before any 2024 evaluation.
  On 10 development trials, an early version paraphrased drug knowledge as "quotes", so a separate unverified
  `rationale` field was added before the full run. See [prompt v3](#prompt-v3-section-aware-evidence) below.

### Prompt v3: section-aware evidence

Prompt v3 splits each record into **Section A** (title, phase, conditions, interventions, summary, description) and
**Section B** (eligibility, primary outcomes). The quote for purpose, molecule type or CADRO must be a verbatim substring of
Section A, so an eligibility criterion such as "amyloid positivity by PET" can no longer count as evidence of the drug's target.
The model may use its knowledge of the named agent, in a separate, unverified `rationale` field. v3 was frozen before
any 2024 evaluation and was run once on all 226 trials.

| Llama 3.1 8B | v2 held-out | v3 held-out | v2 2025 | v3 2025 |
|---|---|---|---|---|
| Coverage (purpose+mol.+CADRO) | 67% | 63% | 68% | 63% |
| Agreement on accepted | 55% | **76%** | 66% | **79%** |
| CADRO agreement on accepted | 24% | **50%** | 48% | **62%** |
| CADRO agreement, no abstention | 25% | 36% | 45% | 50% |

Is the gain real or a shortcut? Two checks:
- **The gain also holds without abstention** (CADRO 25% → 36% on held-out), so it is not just stricter filtering.
- **The quotes did not get weaker.** Accepted mechanism labels whose evidence is only the drug's name: 7% with v3, against 9%
  with v2 on 2025 (`evidence.fraction_accepted_mechanism_evidence_is_agent_name_only`).

The cost: fewer quotes verify (82% vs 88% of samples), mainly because the model still sometimes paraphrases.
The `rationale` field is not verified, and labels drawn from the model's own knowledge of a drug are only as reliable as that knowledge.

### Secondary task: which trials are in the pipeline?

Applying the report's stated inclusion rules (Phase 1–3, drug or biologic, active on 2025-01-01, approximated with
registration and primary-completion dates) to the December 2026 snapshot selects 192 trials. Of these, 134 are in the report
(precision 0.70, recall 0.74). Most gold trials the rule misses now show a primary completion date before 2025-01-01, and 9
are registered as `EARLY_PHASE1` ([`results/inclusion.json`](results/inclusion.json)). The rule was not tuned to the gold set.

## How it works

```
ClinicalTrials.gov API v2 ──► dated snapshot (data/raw/2026-12-06)      2024 + 2025 report tables (docx / JATS)
                                     │                                               │
     record text: title, phase, conditions, interventions, summary,         build_gold.py ──► gold_2024.csv (164)
     description | primary outcomes, eligibility                                          gold_2025.csv (182)
                                     │                                               │
     label.py: Qwen 2.5 7B / Llama 3.1 8B via Ollama; 4 samples (T=0 + 3×T=0.7,       │
     fixed seeds); JSON constrained to allowed labels; {evidence_quote, label, conf.} │
                                     │                                               │
     verify.py: quote must be an exact substring (whitespace-normalised);            │
     accept iff ≥3/4 verified votes agree, else ABSTAIN → human review               │
                                     └──────────► evaluate.py / compare.py ◄─────────┘
```

- **No leakage of answers.** `label.py` reads only the `nct_id` column of the gold files. The model never sees either report or any label.
- **Pretraining contamination.** Llama 3.1's pretraining cutoff is December 2023, before both reports. Qwen 2.5 was released in September 2024, after the
  2024 report and before the 2025 report. Qwen could in principle have seen the 2024 report's tables, but its 2025 results, which cannot be contaminated, are as strong as its held-out
  results. Both models may know older pipeline reports (2016–2023), which share some long-running trials.
- **Gold sets** match the papers' counts exactly: 2025 has 182 trials and 138 agents, 2024 has 164 trials and 127 agents. NCT IDs are
  given in the tables, so no name matching was needed. All 10 manual normalisations are logged in [`data/gold/README.md`](data/gold/README.md).
- **Schema.** Field definitions in [`data/gold/schema.json`](data/gold/schema.json) are quoted from the report's Methods.
- **Reproducible.** Every LLM call is cached by sha256(model, system prompt, prompt, options, output schema). The cache (`data/outputs/llm_cache/`) and the registry snapshot of the gold trials are committed.

## How to reproduce

```bash
make env          # Python 3.11+ venv from requirements.txt (tested on 3.15)
make gold-source  # download the reports' tables (Europe PMC, open access)
make all          # gold sets → labels (from cache) → metrics → figures → model comparison → tests
```

`make all` runs offline from the committed snapshot and LLM cache in about a minute; no GPU is needed. To recompute the labels,
delete `data/outputs/llm_cache/`, then run `ollama pull qwen2.5:7b llama3.1:8b`, set `OLLAMA_NUM_PARALLEL=4`, and run `make label-all`.
On the hardware used (Apple M6, 16 GB RAM), the measured wall-clock times were 38 min for Llama 3.1 8B v2 on 182 trials
(728 calls), plus 8 min for the 44 held-out trials, 42 min for Qwen 2.5 7B v2 on all 226 trials (904 calls), and 60 min for Llama 3.1 8B v3 on all 226 trials. Parallel GPU batching is not bit-exact, so regenerated outputs may differ slightly from the cache.
`make data` downloads a new dated registry snapshot.

```
src/      fetch_trials  build_gold  schema  label  verify  evaluate  compare  figures  inclusion  report_table
data/     raw/<date>/ (snapshot)   gold/ (2024 + 2025 gold, schema, logs)   outputs/ (labels per run, LLM cache)
results/  metrics.json  summary.json  per_trial.csv  disagreements.csv  review/  runs/<run>__<set>/  figures/  v1_prompt/
tests/    test_verify.py  test_schema.py   (11 tests)
```

## Limitations

What this version addresses, and what remains:

| Limitation in the first version | Status |
|---|---|
| One model | **Addressed:** two open models compared (Qwen 2.5 7B, Llama 3.1 8B) |
| One year; prompt revised on the test set | **Addressed:** the 2024 report gives a held-out set of 44 trials, never used for prompt design. It is small, so the CIs are wide (CADRO ±20 points) |
| No sense of the achievable ceiling | **Addressed:** expert cross-year consistency measured (CADRO 92.5%) |
| Quote verification checks existence, not support | **Partly addressed:** prompt v3 rejects quotes from eligibility/outcome sections, which raised held-out agreement from 55% to 76% (Llama). A Section A quote can still be irrelevant, and the knowledge-based `rationale` is not verified |
| Registry drift | **Measured, not removed.** 161 of 182 records were updated after 2025-01-01. ClinicalTrials.gov's version-history endpoint refuses automated clients, so historical records were not retrieved. Agreement is not lower for updated records (75% vs 64%, n=161 vs 21) |

Still open:

- **CADRO is hard for 7–8B models.** It is well below the expert ceiling, partly because the report's curators use sources beyond the registry.
- **Small held-out set** (44 trials), one held-out year, and one reviewer for disagreement causes.
- **Gold derived from published tables.** Labels are per agent and evaluated per trial. Text and table counts differ slightly in 2025 (documented).
- **Not evaluated:** repurposed status, which the report gives only in aggregate, and the specific neuropsychiatric target.

## Next steps

1. **Qwen 2.5 7B with prompt v3** (≈45 min on this laptop), combining the higher-coverage model with the better prompt.
2. **More report years.** Add 2020–2023 as gold years, giving several hundred held-out trials and tighter CIs.
3. **Larger open models** (e.g. 70B-class models on a GPU cluster) with the same cache and evaluation, to see how much of the CADRO gap is model size.
4. **Evidence beyond the registry.** Linked PubMed abstracts and sponsor pipeline pages, with the same verbatim-quote verification.
5. **Inclusion step.** Reproduce the report's trial selection with registry history once a permitted source is available (e.g. AACT snapshots).
6. **Other diseases** (Parkinson's disease, ALS), and **release the benchmark** (trial IDs, labels, verified evidence) within the source licences.

## Sources and licence

- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Leisgang-Osse AM, Cheng F. Alzheimer's disease drug development
  pipeline: 2025. *Alzheimer's Dement (N Y)*. 2025;11:e70098. doi:10.1002/trc2.70098 (open access, CC BY).
- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Cheng F. Alzheimer's disease drug development pipeline: 2024.
  *Alzheimer's Dement (N Y)*. 2024;10(2):e12465. PMID 38659717 (open access).
- ClinicalTrials.gov, U.S. National Library of Medicine, API v2 (https://clinicaltrials.gov/data-api/api). Snapshot date 2026-12-06.
- The reports' source files are downloaded by `make gold-source` and not redistributed. `data/gold/gold_*.csv` are derived tables, with attribution.
- Code: MIT licence ([LICENSE](LICENSE)).
