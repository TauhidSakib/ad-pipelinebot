PY := .venv/bin/python
EPMC := https://www.ebi.ac.uk/europepmc/webservices/rest
CURL := curl -sSfL --retry 6 --retry-delay 10 --retry-all-errors
.PHONY: hybrid label-v5 all env gold-source gold data mechanism label label10 label-all eval gate conformal compare figures inclusion test

all: gold eval gate conformal hybrid compare figures inclusion test   ## offline rebuild from snapshot + committed caches (no GPU)

env:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

gold-source:                       ## download the report tables (Europe PMC, open access)
	mkdir -p data/gold/source/supp data/gold/source2023 data/gold/source2024 data/gold/source2026
	$(CURL) -o data/gold/source/supp.zip "$(EPMC)/PMC12131090/supplementaryFiles"
	unzip -o -q data/gold/source/supp.zip -d data/gold/source/supp
	$(CURL) -o data/gold/source2023/jats.xml "$(EPMC)/PMC10210334/fullTextXML"
	$(CURL) -o data/gold/source2024/jats.xml "$(EPMC)/PMC11040692/fullTextXML"
	$(CURL) -o data/gold/source2026/jats.xml "$(EPMC)/PMC13140253/fullTextXML"

gold:
	$(PY) src/build_gold.py --year 2025
	$(PY) src/build_gold.py --year 2024
	$(PY) src/build_gold.py --year 2023
	$(PY) src/build_gold.py --year 2026

data:                              ## NEW dated snapshot from ClinicalTrials.gov API v2 (network)
	$(PY) src/fetch_trials.py

mechanism:                         ## ChEMBL mechanism lookup (network; cached in data/raw/chembl/)
	$(PY) src/mechanism.py

label:                             ## primary run (config.yaml); cache-backed
	$(PY) src/label.py --years 2024,2025,2026

label10:
	$(PY) src/label.py --limit 10

label-all:                         ## every run reported in the README (needs Ollama + both models)
	$(PY) src/label.py --model llama3.1:8b --prompt-version 1 --years 2025
	$(PY) src/label.py --model llama3.1:8b --prompt-version 2 --years 2024,2025
	$(PY) src/label.py --model qwen2.5:7b  --prompt-version 2 --years 2024,2025,2026
	$(PY) src/label.py --model llama3.1:8b --prompt-version 3 --years 2024,2025,2026
	$(PY) src/label.py --model qwen2.5:7b  --prompt-version 4 --years 2024,2025,2026
	$(PY) src/label.py --model qwen2.5:7b  --prompt-version 3 --years 2024,2026 --exclude-year 2025   # ChEMBL ablation reference

eval: label
	$(PY) src/evaluate.py

gate:                              ## Llama v3 + Qwen v2 agreement gate (no model calls)
	$(PY) src/gate.py

conformal:                         ## Learn-then-Test thresholds calibrated on 2025 -> results/conformal.json
	$(PY) src/conformal.py

hybrid:                            ## carry-over baseline, hybrid (carry-over + v5 few-shot), amyloid rule -> results/hybrid.json
	$(PY) src/hybrid.py --years 2026,2025,2024

label-v5:                          ## prompt v5 on new-drug trials only (examples from earlier reports only; needs Ollama)
	for y in 2026 2025 2024; do $(PY) src/hybrid.py --write-new-ids $$y && \
	  $(PY) src/label.py --model qwen2.5:7b --prompt-version 5 --test-year $$y --ids-file data/outputs/new_drug_ids_$$y.txt \
	    --out data/outputs/labels_qwen2.5-7b_v5_t$$y.jsonl; done

compare:                           ## every setup x evaluation set -> results/metrics.json, figures/comparison.png
	$(PY) src/compare.py

figures:                           ## coverage-accuracy curve + CADRO confusion matrix
	$(PY) src/figures.py

test:
	$(PY) -m pytest -q tests

inclusion:                         ## secondary task; needs studies_cond.jsonl (not in git: run `make data`)
	@if ls data/raw/*/studies_cond.jsonl >/dev/null 2>&1; then $(PY) src/inclusion.py; else echo "skip inclusion: no condition snapshot"; fi
