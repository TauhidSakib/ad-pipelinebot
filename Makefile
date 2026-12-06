PY := .venv/bin/python
.PHONY: all env gold-source gold data label label10 label-all eval figures compare inclusion test

all: gold eval figures compare inclusion test   ## offline rebuild: snapshot + committed LLM cache (no GPU needed if cache is complete)

env:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

gold-source:                       ## download the 2025 report supporting tables (Europe PMC, open access)
	mkdir -p data/gold/source/supp
	curl -sSfL --retry 3 --retry-delay 2 -o data/gold/source/supp.zip "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC12131090/supplementaryFiles"
	unzip -o -q data/gold/source/supp.zip -d data/gold/source/supp
	mkdir -p data/gold/source2024
	curl -sSfL --retry 3 --retry-delay 2 -o data/gold/source2024/jats.xml "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC11040692/fullTextXML"

gold:
	$(PY) src/build_gold.py --year 2025
	@if [ -f data/gold/source2024/jats.xml ]; then $(PY) src/build_gold.py --year 2024; fi

data:                              ## NEW dated snapshot from ClinicalTrials.gov API v2 (network)
	$(PY) src/fetch_trials.py

label:                             ## primary run (config.yaml); cache-backed
	$(PY) src/label.py --years 2024,2025

label10:
	$(PY) src/label.py --limit 10

label-all:                         ## all runs reported in the README (needs Ollama + both models)
	$(PY) src/label.py --model llama3.1:8b --prompt-version 1 --years 2025
	$(PY) src/label.py --model llama3.1:8b --prompt-version 2 --years 2024,2025
	$(PY) src/label.py --model qwen2.5:7b  --prompt-version 2 --years 2024,2025
	$(PY) src/label.py --model llama3.1:8b --prompt-version 3 --years 2024,2025

eval: label
	$(PY) src/evaluate.py

compare:                           ## every run x {2025 dev, 2024 held-out} -> results/summary.json, figures/comparison.png
	$(PY) src/compare.py

figures:
	$(PY) src/figures.py

test:
	$(PY) -m pytest -q tests

inclusion:                         ## secondary task; needs studies_cond.jsonl (not in git: run `make data`)
	@if ls data/raw/*/studies_cond.jsonl >/dev/null 2>&1; then $(PY) src/inclusion.py; else echo "skip inclusion: no condition snapshot"; fi
