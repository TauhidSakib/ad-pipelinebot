"""Download a dated snapshot of Alzheimer's trials from the ClinicalTrials.gov API v2.

Writes data/raw/<YYYY-MM-DD>/studies_cond.jsonl (all studies for query.cond=Alzheimer Disease)
and data/raw/<date>/studies_gold.jsonl (every gold NCT ID fetched by ID, so gold trials missed by
the condition query are still covered). data/raw/SNAPSHOT points to the snapshot used downstream.
Everything after this step runs offline from the snapshot.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
API = "https://clinicaltrials.gov/api/v2/studies"
HEADERS = {"User-Agent": "ad-pipelinebot/0.1 (research prototype)"}


def _get(url: str, params: dict) -> dict:
    """GET with simple retry/backoff."""
    for attempt in range(5):
        r = requests.get(url, params=params, headers=HEADERS, timeout=60)
        if r.status_code == 200:
            return r.json()
        time.sleep(2 ** attempt)
    r.raise_for_status()
    return {}


def fetch_condition(cond: str) -> list[dict]:
    """All studies matching a condition query, following pageToken pagination."""
    studies, token = [], None
    while True:
        params = {"query.cond": cond, "pageSize": 1000, "format": "json"}
        if token:
            params["pageToken"] = token
        page = _get(API, params)
        studies += page.get("studies", [])
        token = page.get("nextPageToken")
        print(f"  fetched {len(studies)}", flush=True)
        if not token:
            return studies


def fetch_ids(ids: list[str]) -> list[dict]:
    """Fetch full records for specific NCT IDs."""
    return [_get(f"{API}/{nct}", {"format": "json"}) for nct in ids]


def main() -> None:
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    date = dt.date.today().isoformat()
    out = ROOT / "data/raw" / date
    out.mkdir(parents=True, exist_ok=True)
    cond = fetch_condition(cfg["data"]["condition_query"])
    with open(out / "studies_cond.jsonl", "w") as f:
        for s in cond:
            f.write(json.dumps(s) + "\n")
    gold_ids = sorted(pd.read_csv(ROOT / cfg["paths"]["gold"]).nct_id)
    gold = fetch_ids(gold_ids)
    with open(out / "studies_gold.jsonl", "w") as f:
        for s in gold:
            f.write(json.dumps(s) + "\n")
    in_cond = {s["protocolSection"]["identificationModule"]["nctId"] for s in cond}
    meta = {"date": date, "api": API, "condition_query": cfg["data"]["condition_query"],
            "n_condition_studies": len(cond), "n_gold_fetched": len(gold),
            "n_gold_in_condition_query": len(set(gold_ids) & in_cond)}
    json.dump(meta, open(out / "snapshot_meta.json", "w"), indent=1)
    (ROOT / "data/raw/SNAPSHOT").write_text(date + "\n")
    print(meta)


if __name__ == "__main__":
    main()
