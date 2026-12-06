"""Build the gold label set from the 2025 pipeline report's supplementary Tables S1-S3.

Source: Cummings J. et al., "Alzheimer's disease drug development pipeline: 2025",
Alzheimer's & Dementia: TRCI 2025; 11:e70098 (PMC12131090). Tables S1 (Phase 3),
S2 (Phase 2) and S3 (Phase 1) are distributed as .docx supporting-information files.

Each table row is one agent; an agent can list several NCT IDs (one per paragraph
inside the "Clinical Trial" cell). We explode rows to one row per (agent, NCT ID).
Every manual decision is recorded in data/gold/manual_fixes.json and README.md.
"""
from __future__ import annotations

import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import argparse
import html as htmllib

import pandas as pd

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ROOT = Path(__file__).resolve().parents[1]
SUPP = ROOT / "data/gold/source/supp"
TABLES = {  # file -> (phase, table label in the paper)
    "TRC2-11-e70098-s002.docx": ("Phase 3", "Table S1"),
    "TRC2-11-e70098-s001.docx": ("Phase 2", "Table S2"),
    "TRC2-11-e70098-s004.docx": ("Phase 1", "Table S3"),
}
NCT_RE = re.compile(r"NCT\d{8}")
# 2024 report: Tables 1-3 are inline in the article (JATS XML from Europe PMC, PMC11040692).
JATS_2024 = ROOT / "data/gold/source2024/jats.xml"
TABLES_2024 = {"trc212465-tbl-0001": ("Phase 3", "Table 1"), "trc212465-tbl-0002": ("Phase 2", "Table 2"),
               "trc212465-tbl-0003": ("Phase 1", "Table 3")}


def _clean(s: str) -> str:
    """Unescape HTML, unify Unicode hyphens (U+2010/2011/2013) to '-', collapse whitespace."""
    s = htmllib.unescape(s)
    for h in ("\u2010", "\u2011", "\u2013"):
        s = s.replace(h, "-")
    return " ".join(s.split())


def read_jats_tables(path: Path) -> dict[str, list[list[list[str]]]]:
    """Parse the 2024 inline tables into table id -> rows -> cells -> text parts."""
    t = path.read_text()
    out = {}
    for tid in TABLES_2024:
        seg = t[t.find(f'id="{tid}"'):]
        seg = seg[: seg.find("</table-wrap>")]
        rows = []
        for tr in re.findall(r"<tr.*?</tr>", seg, re.S):
            cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)
            rows.append([[x for x in (_clean(p) for p in re.split(r"<[^>]+>", c)) if x] for c in cells])
        out[tid] = rows
    return out


def _cell_paragraphs(tc: ET.Element) -> list[str]:
    """Return the non-empty paragraph texts of one table cell."""
    out = []
    for p in tc.iter(W + "p"):
        txt = "".join(t.text or "" for t in p.iter(W + "t")).strip()
        if txt:
            out.append(txt)
    return out


def read_docx_table(path: Path) -> list[list[list[str]]]:
    """Parse the first table of a .docx into rows -> cells -> paragraphs."""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    tbl = next(root.iter(W + "tbl"))
    rows = []
    for tr in tbl.iter(W + "tr"):
        rows.append([_cell_paragraphs(tc) for tc in tr.findall(W + "tc")])
    return rows


def split_purpose(purpose: str) -> tuple[str, str, str]:
    """Split the report's 'Therapeutic Purpose' cell into (purpose_class, molecule_type, nps_target).

    The tables encode biologic vs small molecule inside this cell for DTTs
    ("DTT biologic", "DTT small molecule"); symptomatic agents carry no molecule type.
    """
    p = purpose.strip()
    low = p.lower()
    if low.startswith("undisclosed"):
        # MANUAL: 'Undisclosed' / 'Undisclosed biologic' -> purpose not evaluable (NA)
        return "NA", ("biologic" if "biologic" in low else ""), ""
    if low.startswith("disease-modifying") or low.startswith("disease modifying"):
        # MANUAL (2024): the 2024 report says 'Disease-modifying ...'; the 2025 report renamed DMT to DTT.
        low = "dtt" + low[len("disease-modifying"):]
    if low.startswith("dtt"):
        mol = "biologic" if "biologic" in low else "small molecule" if "small" in low else "UNSPECIFIED"
        return "DTT", mol, ""
    if low.startswith("cognitive"):
        return "Cognitive enhancement", "", ""
    if low.startswith("neuropsychiatric"):
        m = re.search(r"\(([^)]*)\)?", p)  # MANUAL: one cell lacks the closing ')'

        return "Neuropsychiatric symptom treatment", "", (m.group(1).strip() if m else "")
    return "UNPARSED:" + p, "", ""


# MANUAL: canonical CADRO spellings (tables mix capitalisation). Keys are lower-cased table strings.
CADRO_CANON = {
    "neurotransmitter receptors": "Neurotransmitter Receptors",
    "apoe, lipids and lipoprotein receptors": "APOE, Lipids and Lipoprotein Receptors",
    "gut-brain axis": "Gut-Brain Axis",
    "multiple": "Multi-target",   # MANUAL: 'Multiple' (2 orexin antagonists) is not in the paper's list; merged with 'multitarget'
    "undisclosed": "NA",          # MANUAL: undisclosed mechanism -> not evaluable
}


def canon_cadro(c: str) -> str:
    """Map a table CADRO string to its canonical form: CADRO_CANON, else a case-insensitive schema match."""
    key = _clean(c).lower()
    if key in CADRO_CANON:
        return CADRO_CANON[key]
    labels = json.loads((ROOT / "data/gold/schema.json").read_text())["fields"]["cadro"]["labels"]
    for lab in labels:
        if lab.lower() == key:
            return lab
    return _clean(c)


def _tables(year: int):
    """Yield (phase, table label, rows) for a report year."""
    if year == 2025:
        for fname, (phase, label) in TABLES.items():
            yield phase, label, read_docx_table(SUPP / fname)
    elif year == 2024:
        parsed = read_jats_tables(JATS_2024)
        for tid, (phase, label) in TABLES_2024.items():
            yield phase, label, parsed[tid]
    else:
        raise ValueError(year)


def build(year: int = 2025) -> tuple[pd.DataFrame, list]:
    """Build the agent x trial gold table for one report year."""
    records, log = [], []
    for phase, label, rows in _tables(year):
        header = [" ".join(c).lower() for c in rows[0]]
        assert header[0] == "agent" and header[1] == "therapeutic purpose" and header[2].startswith("cadro") \
            and header[4] == "clinical trial", header
        for i, r in enumerate(rows[1:], start=2):
            if len(r) < 5 or not r[0]:
                log.append({"table": label, "row": i, "issue": "empty or short row skipped", "cells": r})
                continue
            agent = _clean(" ".join(r[0]))
            purpose = _clean(" ".join(r[1]))
            cadro = _clean(" ".join(r[2]))
            moa = _clean(" ".join(r[3]))
            ncts = NCT_RE.findall(" ".join(r[4]))
            if not ncts:
                log.append({"table": label, "row": i, "agent": agent, "issue": "no NCT ID in row"})
                continue
            pclass, mol, nps = split_purpose(purpose)
            for nct in ncts:
                records.append(dict(
                    nct_id=nct, agent=agent, phase=phase, therapeutic_purpose_raw=purpose,
                    therapeutic_purpose=pclass, molecule_type=mol, nps_target=nps,
                    cadro_raw=cadro, cadro=canon_cadro(cadro), mechanism_of_action=moa, source_table=label, source_row=i,
                ))
    df = pd.DataFrame(records)
    return df, log


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2025, choices=[2024, 2025])
    year = ap.parse_args().year
    df, log = build(year)
    out = ROOT / "data/gold"
    df.to_csv(out / f"gold_{year}_agent_trial.csv", index=False)

    # Trial-level gold: one row per NCT ID. A trial testing >1 agent (combination)
    # gets its labels only if all its agent rows agree; otherwise the field is marked MULTI.
    def agg(s: pd.Series) -> str:
        u = sorted(set(s))
        return u[0] if len(u) == 1 else "MULTI:" + " | ".join(u)

    fields = ["agent", "phase", "therapeutic_purpose", "molecule_type", "nps_target", "cadro",
              "mechanism_of_action", "source_table"]
    trial = df.groupby("nct_id")[fields].agg(agg).reset_index()
    trial["n_agent_rows"] = df.groupby("nct_id").size().values
    trial.to_csv(out / f"gold_{year}.csv", index=False)
    json.dump(log, open(out / (f"build_log_{year}.json" if year != 2025 else "build_log.json"), "w"), indent=1)

    print(f"agent-trial rows: {len(df)}; unique trials: {trial.nct_id.nunique()}; unique agents: {df.agent.nunique()}")
    print("by phase (trials):", trial.phase.value_counts().to_dict())
    print("agents by phase:", df.groupby("phase").agent.nunique().to_dict())
    print("purpose:", Counter(df.drop_duplicates('agent').therapeutic_purpose))
    print("CADRO values:", Counter(df.cadro))
    print("log entries:", len(log))
    multi = trial[trial.apply(lambda r: any(str(v).startswith("MULTI:") for v in r.values), axis=1)]
    print("trials with MULTI fields:\n", multi.to_string() if len(multi) else "none")


if __name__ == "__main__":
    sys.exit(main())
