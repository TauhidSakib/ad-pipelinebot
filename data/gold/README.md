> **Not redistributed.** The pipeline reports are CC BY-NC (2023) or CC BY-NC-ND (2024–2026), so this repository ships
> only the code and the documentation below. `make gold-source gold` rebuilds every `gold_*.csv` locally from the
> open-access articles.

# Gold set: 2025 AD drug development pipeline report

**Source.** Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Leisgang-Osse AM, Cheng F. *Alzheimer's disease drug
development pipeline: 2025.* Alzheimer's Dement (N Y). 2025;11:e70098. doi:10.1002/trc2.70098 · PMC12131090 · PMID 40463637.
Open access (CC BY-NC-ND 4.0). The supporting-information files were downloaded from Europe PMC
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

---

# Gold set: 2024 report (held-out year)

**Source.** Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Cheng F. *Alzheimer's disease drug development pipeline: 2024.*
Alzheimer's Dement (N Y). 2024;10(2):e12465. PMC11040692 · PMID 38659717. Open access (CC BY-NC-ND 4.0). In this edition, Tables 1–3 (Phase 3/2/1)
are inline in the article. They are parsed from the Europe PMC JATS XML (`make gold-source` saves it to `data/gold/source2024/jats.xml`).

`python src/build_gold.py --year 2024` → `gold_2024.csv`.

**Sanity check:** 164 trials and 127 agents; trials by phase 48 / 90 / 26 and agents by phase 32 / 81 / 25 (Phase 3 / 2 / 1). All match the
2024 abstract exactly.

**Manual decisions (2024):**

| # | Decision | Why |
|---|---|---|
| 7 | Purpose `Disease-modifying biologic` / `Disease-modifying small molecule` → `DTT` + molecule type | the 2025 report renamed DMT to DTT ("named according to their intention"); same category |
| 8 | Purpose `Neuropsychiatric symptom` → `Neuropsychiatric symptom treatment` | shorter wording of the same category |
| 9 | CADRO capitalisation unified, matched case-insensitively against `schema.json` (e.g. `ApoE, lipids and lipoprotein receptors`, `Oxidative stress`) | spelling only |
| 10 | Unicode hyphens (U+2010) → `-` | encoding only |

**Held-out split.** 120 trials appear in both reports. The **44 trials that appear only in the 2024 report** are the held-out set.
Prompt v2 was frozen before the 2024 tables were parsed, and v3 was frozen before any 2024 evaluation.

**Expert cross-year consistency.** On the 120 trials in both reports, the 2024 and 2025 labels agree for phase 99%, purpose 96%,
molecule type 94% and CADRO 92.5% (`results/metrics.json`). For example, sirolimus is *Proteostasis/Proteinopathies* in 2024 and
*Vasculature* in 2025. This gives a rough ceiling for automatic agreement, and shows that some category boundaries are genuinely ambiguous.

# Gold sets: 2023 and 2026 reports

**Sources.**
- Cummings J, Zhou Y, Lee G, Zhong K, Fonseca J, Cheng F. *Alzheimer's disease drug development pipeline: 2023.*
  Alzheimer's Dement (N Y). 2023;9(2):e12385. doi:10.1002/trc2.12385 · PMC10210334 · PMID 37251912. Open access (CC BY-NC 4.0).
- Cummings JL, Zhou Y, Yang Y, Zhong K, Fonseca J, Osse AL, Cheng F. *Alzheimer's disease drug development pipeline: 2026.*
  Alzheimer's Dement (N Y). 2026;12(2):e70251. doi:10.1002/trc2.70251 · PMC13140253 · PMID 42095064. Open access (CC BY-NC-ND 4.0).

Both are parsed from the Europe PMC JATS XML, Tables 1–3 (`make gold-source` saves them to `data/gold/source2023/` and
`source2026/`; not redistributed). `python src/build_gold.py --year 2023|2026`.

**Sanity checks:** 2023 has **187 trials / 141 agents** (Phase 3 / 2 / 1 trials: 55 / 99 / 33). 2026 has **192 trials / 158 agents**
(54 / 89 / 49). Both match the papers' counts.

**Order of work.** The prompts were frozen (git tag `prompts-frozen`) before either table was parsed. 2026 was then labelled
once with the frozen prompts v2–v4 as an untouched test year. Prompt v5 and the amyloid rule were written later, after
the 2026 results had been seen (see the main README). 2023 is used for expert cross-year consistency and as a
source of retrieval examples for later years. It was not labelled by the models.

**Manual decisions (2023, 2026):**

| # | Year | Decision | Why |
|---|---|---|---|
| 11 | 2023 | Table rows whose first non-empty cell is an NCT ID are continuation rows of the agent above. They inherit its labels (37 rows, all logged in `build_log_2023.json`) | the JATS tables use empty `<td/>` cells for the repeated agent columns |
| 12 | 2023 | Purpose `DMT, biologic` / `DMT, small molecule` → `DTT` + molecule type; one `DM, biologic` read as `DMT` | DMT was renamed DTT in 2025; `DM` is a typo |
| 13 | 2023 | `Sx, cognition` → Cognitive enhancement; `Sx, behavior` → Neuropsychiatric symptom treatment | `Sx` = symptomatic; same categories |
| 14 | 2023 | CADRO `Aβ` → Amyloid beta; capitalisation and `, and` variants unified | spelling only |
| 15 | 2026 | Purpose `STT; cognition enhancer` → Cognitive enhancement; `STT; neuropsychiatric (x)` → Neuropsychiatric symptom treatment (x kept as `nps_target`); agents with both → `MULTI:` (10 trials) | STT = symptomatic treatment; the 2026 edition splits it by target |
| 16 | 2026 | `STT; other symptoms (seizure)` (levetiracetam) → purpose NA (not evaluable) | no matching purpose category in the schema |
| 17 | 2026 | CADRO `Undisclosed` → NA; `Amyloid-beta`, slash spacing (`Synaptic plasticity/ neuroprotection`) and capitalisation unified | not evaluable / spelling only |
| 18 | 2023, 2026 | Header check accepts `Clinical trial NCT#` as well as `Clinical trial` | column label wording differs between editions |

**Expert cross-year consistency** (`results/metrics.json` → `expert_consistency_all_pairs`): trials listed in consecutive
reports get the same CADRO label 98% (2023↔2024, n=128), 92.5% (2024↔2025, n=120) and 96% (2025↔2026, n=128) of the time.
