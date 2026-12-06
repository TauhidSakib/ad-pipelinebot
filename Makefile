PY := .venv/bin/python
.PHONY: all env gold-source gold data label label10 eval figures test clean-results

all: gold eval figures test        ## offline rebuild from snapshot + cached LLM calls (label is cache-backed)

env:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

gold-source:                       ## download the 2025 report supporting tables (Europe PMC, open access)
	mkdir -p data/gold/source/supp
	curl -sL -o data/gold/source/supp.zip "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC12131090/supplementaryFiles"
	unzip -o -q data/gold/source/supp.zip -d data/gold/source/supp

gold:
	$(PY) src/build_gold.py

data:                              ## NEW dated snapshot from ClinicalTrials.gov API v2 (network)
	$(PY) src/fetch_trials.py

label:                             ## needs `ollama serve` and the model in config.yaml
	$(PY) src/label.py

label10:
	$(PY) src/label.py --limit 10

eval: label
	$(PY) src/evaluate.py

figures:
	$(PY) src/figures.py

test:
	$(PY) -m pytest -q tests
