"""Download a dated snapshot of Alzheimer's trials from the ClinicalTrials.gov API v2.

Writes data/raw/<YYYY-MM-DD>/studies_cond.jsonl (all studies for query.cond=Alzheimer Disease)
and data/raw/<date>/studies_gold.jsonl (every gold NCT ID fetched by ID, so gold trials missed by
the condition query are still covered). data/raw/SNAPSHOT points to the snapshot used downstream.
Everything after this step runs offline from the snapshot.
"""
from __future__ import annotations

import datetime as dt
import json
import re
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


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def strip_contacts(study: dict) -> dict:
    """Drop contactsLocationsModule and results pointOfContact (names, e-mails, phones) and redact any e-mail address. It is not used by the pipeline, and
    leaving it out keeps personal contact details out of the committed snapshot."""
    study.get("protocolSection", {}).pop("contactsLocationsModule", None)
    study.get("resultsSection", {}).get("moreInfoModule", {}).pop("pointOfContact", None)
    return json.loads(EMAIL.sub("[email removed]", json.dumps(study)))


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


def add_missing() -> None:
    """Append records for gold IDs (any gold_*.csv) missing from the current snapshot. Existing records are untouched."""
    snap = (ROOT / "data/raw/SNAPSHOT").read_text().strip()
    path = ROOT / "data/raw" / snap / "studies_gold.jsonl"
    have = {json.loads(l)["protocolSection"]["identificationModule"]["nctId"] for l in open(path)}
    want = set()
    for g in sorted((ROOT / "data/gold").glob("gold_20??.csv")):
        want |= set(pd.read_csv(g).nct_id)
    missing = sorted(want - have)
    with open(path, "a") as f:
        for s in fetch_ids(missing):
            f.write(json.dumps(strip_contacts(s)) + "\n")
    meta_p = ROOT / "data/raw" / snap / "snapshot_meta.json"
    meta = json.load(open(meta_p))
    meta.setdefault("appended", []).append({"date": dt.date.today().isoformat(), "n_records": len(missing),
                                            "reason": "gold IDs from additional report years"})
    json.dump(meta, open(meta_p, "w"), indent=1)
    print(f"appended {len(missing)} records to {path}")


def main() -> None:
    import sys
    if "--add-missing" in sys.argv:
        return add_missing()
    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    date = dt.date.today().isoformat()
    out = ROOT / "data/raw" / date
    out.mkdir(parents=True, exist_ok=True)
    cond = fetch_condition(cfg["data"]["condition_query"])
    with open(out / "studies_cond.jsonl", "w") as f:
        for s in cond:
            f.write(json.dumps(strip_contacts(s)) + "\n")
    gold_ids = sorted(pd.read_csv(ROOT / cfg["paths"]["gold"]).nct_id)
    gold = fetch_ids(gold_ids)
    with open(out / "studies_gold.jsonl", "w") as f:
        for s in gold:
            f.write(json.dumps(strip_contacts(s)) + "\n")
    in_cond = {s["protocolSection"]["identificationModule"]["nctId"] for s in cond}
    meta = {"date": date, "api": API, "condition_query": cfg["data"]["condition_query"],
            "n_condition_studies": len(cond), "n_gold_fetched": len(gold),
            "n_gold_in_condition_query": len(set(gold_ids) & in_cond)}
    json.dump(meta, open(out / "snapshot_meta.json", "w"), indent=1)
    (ROOT / "data/raw/SNAPSHOT").write_text(date + "\n")
    print(meta)


if __name__ == "__main__":
    main()
