# AD-PipelineBot

**An open-model, evidence-grounded prototype that attempts to reproduce the expert labels of the annual
*Alzheimer's disease drug development pipeline* report from ClinicalTrials.gov records, and that flags for human
review the cases where it is unsure.**

## Summary

A local Llama 3.1 8B model (via Ollama, on a 16 GB Apple-silicon laptop) labelled all 182 trials in the 2025 pipeline
report with four fields: phase, therapeutic purpose, biologic vs small molecule, and CADRO category. For every label
the model must quote evidence from the trial record. Code checks that the quote appears in the record exactly, and a
label is accepted only when at least 3 of 4 samples agree on it with a verified quote. **Across 4 fields × 182 trials,
the model labels 76% of cells automatically with 77% agreement with the expert report; the remaining 24% are flagged
for human review.** That pooled figure is lifted by phase, which is nearly copied from a structured registry field. **Excluding phase, the model
labels 68% of cells automatically with 66% agreement; the remaining 32% are flagged for human review.** On the hardest field,
CADRO mechanism category, it labels 60% of trials with 48% agreement (keyword rules: 34%; majority class: 23%).
**This 8B model is not yet a substitute for expert curation of mechanism or purpose.** The prototype's value is the
reproducible, auditable pipeline and benchmark, not these accuracies.

![Coverage vs agreement](results/figures/coverage_accuracy.png)

*Each line raises the number of verified votes needed to accept a label (from ≥1 to all 4 of 4). Circles mark the
operating point (≥3 of 4). Dotted lines show the majority-class baseline for each field.*

## Results (prompt v2, `results/metrics.json`)

| Field | n | Coverage | Agreement on accepted | Agreement, all (abstain = wrong) | LLM, no abstention | Keyword rules | Majority class |
|---|---|---|---|---|---|---|---|
| Phase | 182 | 98% | 99% | 97% | 98% | – | 47% |
| Therapeutic purpose | 179 | 59% | 68% | 40% | 64% | 59% | 72% |
| Biologic vs small molecule | 131 | 91% | 80% | 73% | 78% | – | 55% |
| CADRO category | 179 | 60% | 48% | 29% | 45% | 34% | 23% |

- **CADRO macro-F1:** 0.20 for the abstaining model (abstentions count as wrong), 0.34 for the same LLM without
  abstention, and 0.17 for keyword rules.
- **Evidence:** 88% of the 2,912 per-field samples gave a quote that is an exact substring of the record. All
  samples were valid JSON with an allowed label, because constrained decoding enforces this.
- **Therapeutic purpose is below the majority-class baseline** (68% vs 72%). The model still over-assigns
  "Cognitive enhancement" to disease-targeted trials (45 of 129 DTT trials under greedy decoding).
- **Whole trials:** 36% of trials had every evaluable field accepted, and 37% of those matched the report on all
  fields.
- **"n" differs between fields** because report cells marked *Undisclosed* are excluded, and molecule type is given
  only for DTTs. See [`data/gold/README.md`](data/gold/README.md).

### Where the confident disagreements come from

There are 116 accepted labels that differ from the report (CADRO 56, purpose 34, molecule type 24, phase 2). The
20 most confident, plus both phase cases, were reviewed by hand ([`results/disagreements.csv`](results/disagreements.csv)):

| Likely cause | Count |
|---|---|
| model error | 14 |
| ambiguous definition | 5 |
| mechanism not stated in registry record | 2 |
| registry changed after report date (possible) | 1 |
| possible report inconsistency | 0 |

The main failure mode is clear: the model takes **eligibility biomarker criteria** (e.g. "amyloid positivity by PET")
as evidence of the **drug's target**, so it over-predicts *Amyloid beta*. Each such quote is verbatim, which shows the
limit of quote verification: it proves the quote exists, not that it supports the label. A second cause is that the
report's mechanism labels draw on literature and sponsor information that is often absent from the registry text. A
fifth cause, "mechanism not stated in registry record", was added to the four planned ones because neither "model
error" nor "ambiguous definition" fits those cases.

### Prompt revision (disclosed)

The first prompt (v1) listed the bare label "DTT" without expanding it. The model then labelled most DTT trials as
"Cognitive enhancement", giving 36% agreement on purpose. Prompt v2 adds one paragraph that glosses the three purpose
labels using the report's own definitions. Nothing else changed. **Because this fix was made after seeing results on the same 182 trials,
the v2 purpose numbers may be optimistic.** Both runs are kept: set `prompt_version: 1` in `config.yaml` to reproduce v1
([`results/v1_prompt/`](results/v1_prompt/)).

| Field | v1 coverage | v1 agreement | v2 coverage | v2 agreement |
|---|---|---|---|---|
| Phase | 98% | 98% | 98% | 99% |
| Therapeutic purpose | 59% | 36% | 59% | 68% |
| Biologic vs small molecule | 88% | 78% | 91% | 80% |
| CADRO category | 56% | 44% | 60% | 48% |
| Pooled | 74% | 70% | 76% | 77% |

### Secondary task: which trials are in the pipeline?

Applying the report's stated inclusion rules (Phase 1–3, drug or biologic, active on 2025-01-01, approximated with
registration and primary-completion dates) to the December 2026 registry snapshot selects 192 trials. Of these, 134
are in the report (precision 0.70, recall 0.74). Most gold trials that the rule misses now show a primary completion
date before 2025-01-01, and 9 are registered as `EARLY_PHASE1`. That is registry drift, and a gap between dates and
status. Details are in [`results/inclusion.json`](results/inclusion.json). The rule was not tuned to the gold set.

## How it works

```
ClinicalTrials.gov API v2 ──► dated snapshot (data/raw/2026-12-06)        2025 report Tables S1–S3 (.docx)
                                     │                                                 │
                         record text (title, summary, description,             build_gold.py ──► gold_2025.csv
                         interventions, conditions, phase, eligibility,                  (182 trials, 138 agents)
                         primary outcomes)                                                │
                                     │                                                    │
            label.py: Llama 3.1 8B, 4 samples (T=0 + 3×T=0.7, fixed seeds),               │
            JSON constrained to allowed labels, {evidence_quote, label, confidence}       │
                                     │                                                    │
            verify.py: quote must be an exact substring (whitespace-normalised)           │
            accept label iff ≥3/4 verified votes agree, else ABSTAIN → human review       │
                                     └───────────────► evaluate.py ◄──────────────────────┘
```

- **No leakage.** `label.py` reads only the `nct_id` column of the gold file. The model never sees the report or its
  labels. The model may know well-studied drugs from pretraining, which is not leakage of the report but should be kept in mind.
- **Gold set.** Built from the report's supplementary Word tables, which list NCT IDs, so no name matching was needed.
  It matches the paper's counts exactly: 182 trials and 138 agents; 48/86/48 trials and 31/75/45 agents in Phase 3/2/1.
  Six manual normalisations are logged in [`data/gold/README.md`](data/gold/README.md).
- **Schema.** The field definitions in [`data/gold/schema.json`](data/gold/schema.json) are quoted from the report's
  Methods, with sources noted.
- **Caching.** Every LLM call is cached by sha256(model, prompt, options); `data/outputs/llm_cache/` is committed.

## How to reproduce

```bash
make env          # Python 3.11+ venv from requirements.txt (tested on 3.15)
make gold-source  # download the report's supporting tables (Europe PMC, open access)
make all          # gold → labels (from committed cache) → metrics → figure → tests (inclusion step runs only after `make data`)
```

`make all` runs offline from the committed snapshot and LLM cache in under a minute; no GPU is needed. To recompute the labels
from scratch, delete `data/outputs/llm_cache/`, run `ollama pull llama3.1:8b`, set `OLLAMA_NUM_PARALLEL=4`
and run `make label`. On the hardware used (Apple M6, 16 GB RAM) this took about 35 minutes for 728 calls (182 trials × 4
samples). `make data` downloads a new dated registry snapshot. With parallel requests on the GPU, regenerated outputs may
differ slightly from the cache because floating-point batching is not bit-exact.

```
src/        fetch_trials.py  build_gold.py  schema.py  label.py  verify.py  evaluate.py  figures.py  inclusion.py  report_table.py
data/       raw/<date>/ (registry snapshot)   gold/ (gold set, schema, build log)   outputs/ (labels, LLM cache)
results/    metrics.json  per_trial.csv  disagreements.csv  disagreements_review.csv  inclusion.json  figures/  v1_prompt/
tests/      test_verify.py  test_schema.py
```

## Limitations

- **One small model, one year.** These are Llama 3.1 8B results against the 2025 report only. Larger or newer open
  models may do much better, and this prototype does not show that.
- **The prompt was revised after seeing the results** (see above). There is no held-out year yet.
- **The registry is not the report's only source.** The report assigns mechanism using literature, Alzforum and sponsor
  information. Several confident disagreements are cases where the registry text alone does not state the mechanism.
- **Registry drift.** Records were fetched in December 2026, but the report used the registry as of 2025-01-01. 161
  of the 182 gold trials have a registry update posted after that date. Registry version history was not retrieved, so
  the model may see text the curators did not.
- **The gold set comes from the report's tables.** Six manual normalisations were made, and the text and table counts differ slightly for
  therapeutic purpose (documented, not adjusted). Labels are per agent in the report and are evaluated here per trial.
- **Quote verification checks existence, not support.** A verbatim quote can still be irrelevant to the label (e.g. an
  eligibility criterion).
- **Not evaluated:** repurposed status, which the report gives only in aggregate, and the specific neuropsychiatric target.
- **A single human reviewer** (the author) annotated the disagreement causes. Calling a case "possible report
  inconsistency" or "registry changed" is a hypothesis, not a finding.

## Next steps

1. **Multi-year backtest.** Build gold sets for the 2024 report (and earlier ones). Freeze the prompt on 2024, then test on 2025.
2. **Compare several open models** (Qwen 2.5, Llama 3.x 70B on a GPU cluster) with the same cache and evaluation.
3. **Fix the main error mode.** Separate eligibility and outcome sections from the intervention text, and ask for evidence
   about the *agent*.
4. **Add evidence beyond the registry:** linked PubMed publications and sponsor descriptions, with the same verification.
5. **Other diseases** (Parkinson's disease, ALS) with the same pipeline.
6. **Release the labelled benchmark** (trial IDs + labels + evidence), within the source licences.

## Sources and licence

- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Leisgang-Osse AM, Cheng F. Alzheimer's disease drug development
  pipeline: 2025. *Alzheimer's Dement (N Y)*. 2025;11:e70098. doi:10.1002/trc2.70098 (open access, CC BY). Its supporting
  tables are downloaded by `make gold-source` and not redistributed here. `data/gold/gold_2025.csv` is a derived table, with attribution.
- Cummings J, et al. Alzheimer's disease drug development pipeline: 2024. *Alzheimer's Dement (N Y)*. 2024;10:e12465.
- ClinicalTrials.gov, U.S. National Library of Medicine, API v2 (https://clinicaltrials.gov/data-api/api).
  Snapshot date: 2026-12-06.
- Code: MIT licence ([LICENSE](LICENSE)).
