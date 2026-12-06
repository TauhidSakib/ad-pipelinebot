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
    """Map a table CADRO string to its canonical form (see CADRO_CANON)."""
    return CADRO_CANON.get(c.strip().lower(), c.strip())


def build() -> tuple[pd.DataFrame, list]:
    """Build gold_2025.csv (one row per agent x trial) and return it."""
    records, log = [], []
    for fname, (phase, label) in TABLES.items():
        rows = read_docx_table(SUPP / fname)
        header = [" ".join(c) for c in rows[0]]
        assert header[:5] == ["Agent", "Therapeutic Purpose", "CADRO", "Mechanism of Action", "Clinical Trial"], header
        for i, r in enumerate(rows[1:], start=2):
            if len(r) < 5 or not r[0]:
                log.append({"table": label, "row": i, "issue": "empty or short row skipped", "cells": r})
                continue
            agent = " ".join(r[0])
            purpose = " ".join(r[1])
            cadro = " ".join(r[2])
            moa = " ".join(r[3])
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
    df, log = build()
    out = ROOT / "data/gold"
    df.to_csv(out / "gold_2025_agent_trial.csv", index=False)

    # Trial-level gold: one row per NCT ID. A trial testing >1 agent (combination)
    # gets its labels only if all its agent rows agree; otherwise the field is marked MULTI.
    def agg(s: pd.Series) -> str:
        u = sorted(set(s))
        return u[0] if len(u) == 1 else "MULTI:" + " | ".join(u)

    fields = ["agent", "phase", "therapeutic_purpose", "molecule_type", "nps_target", "cadro",
              "mechanism_of_action", "source_table"]
    trial = df.groupby("nct_id")[fields].agg(agg).reset_index()
    trial["n_agent_rows"] = df.groupby("nct_id").size().values
    trial.to_csv(out / "gold_2025.csv", index=False)
    json.dump(log, open(out / "build_log.json", "w"), indent=1)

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
