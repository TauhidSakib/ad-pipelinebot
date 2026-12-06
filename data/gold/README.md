# Gold set: 2025 AD drug development pipeline report

**Source.** Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Leisgang-Osse AM, Cheng F. *Alzheimer's disease drug
development pipeline: 2025.* Alzheimer's Dement (N Y). 2025;11:e70098. doi:10.1002/trc2.70098 · PMC12131090 · PMID 40463637.
Open access (CC BY). The supporting-information files were downloaded from Europe PMC
(`/webservices/rest/PMC12131090/supplementaryFiles`). The source files live in `data/gold/source/`, which is not
redistributed in git: run `make gold-source` to fetch them.

| Report table | File | Phase |
|---|---|---|
| Table S1 | `TRC2-11-e70098-s002.docx` | Phase 3 |
| Table S2 | `TRC2-11-e70098-s001.docx` | Phase 2 |
| Table S3 | `TRC2-11-e70098-s004.docx` | Phase 1 |

## How it was built (`src/build_gold.py`)

1. The tables are native Word tables, not PDF, so there is **no OCR or PDF table parsing**. Each row is one agent, with columns
   Agent · Therapeutic Purpose · CADRO · Mechanism of Action · Clinical Trial · Lead Sponsor · Start Date · Primary Completion Date.
2. NCT IDs are given in the tables, so **no name-based matching was needed**. A row that lists several NCT IDs (one per paragraph)
   is exploded to one row per trial (`gold_2025_agent_trial.csv`, 185 rows).
3. These are aggregated to one row per trial (`gold_2025.csv`, **182 trials**). One trial lists several agents with different
   labels (NCT01760005, DIAN-TU: 4 agent rows). Its differing fields are stored as `MULTI:a | b`, and any listed label counts as correct.
4. "Therapeutic Purpose" is split into `therapeutic_purpose` (DTT / Cognitive enhancement / Neuropsychiatric symptom treatment) and
   `molecule_type` (biologic / small molecule; given by the report for DTTs only).

**Sanity check against the paper's text:** 182 trials and 138 agents; trials by phase 48 / 86 / 48 and agents by phase 31 / 75 / 45
(Phase 3 / 2 / 1). All of these match the abstract and results exactly. There are 15 distinct CADRO categories after normalisation,
which matches "15 disease processes are targeted".

## Manual decisions (complete log)

| # | Decision | Rows affected | Why |
|---|---|---|---|
| 1 | CADRO capitalisation unified (`Neurotransmitter receptors`→`Neurotransmitter Receptors`, `APOE, lipids and lipoprotein receptors`→`APOE, Lipids and Lipoprotein Receptors`, `Gut-brain Axis`→`Gut-Brain Axis`) | 8 | same category, different spelling across tables |
| 2 | CADRO `Multiple` → `Multi-target` | 2 (lemborexant, suvorexant) | `Multiple` is not in the paper's CADRO list; `multitarget` is. With this merge there are exactly 15 categories, as the paper states |
| 3 | CADRO `Undisclosed` → NA (excluded from CADRO evaluation) | 3 (MK-1167, Polypill, LY4006895) | no gold category |
| 4 | Purpose `Undisclosed` → NA; `Undisclosed biologic` → purpose NA, molecule_type `biologic` | 3 (LY4006895; NIO752 ×2) | no gold purpose; the molecule type is stated |
| 5 | Purpose cell `Neuropsychiatric symptom treatment (agitation` (missing `)`) parsed as agitation | 1 | typo in the table |
| 6 | `DTT Biologic` treated as `DTT biologic` | 1 | capitalisation |

## Field definitions and their provenance

These are in `schema.json`. The definitions are quoted from the Methods of the 2025 report. Label strings follow the tables.
Note: the Methods sentence reads "11 CADRO categories include …" but goes on to list 20. All 20 are offered to the model.

## Known caveats

- **Text vs. table counts.** Counting unique agents in the tables gives 100 DTT + 2 undisclosed, 21 cognitive enhancers and
  15 NPS. The text reports 102 DTT, 20 cognitive and 15 NPS. The gold labels follow the tables, and nothing was adjusted to match the text.
- **Not evaluable.** Per-agent *repurposed* status is not given in the tables (the report derives it from DrugBank and reports only
  totals), so it is not part of the gold set.
- **Trial vs. agent labels.** The report labels agents. We evaluate per trial, using the label of the agent that the trial tests.
