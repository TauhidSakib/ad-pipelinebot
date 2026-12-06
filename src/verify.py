"""Evidence verification: an evidence quote must be an exact substring of the trial record.

Only whitespace is normalised (runs of whitespace collapse to one space, ends stripped).
Case, punctuation and wording must match exactly. Also builds the canonical record text
that is shown to the model, so the model and the verifier see the same string.
"""
from __future__ import annotations

import re

_WS = re.compile(r"\s+")
MIN_QUOTE_CHARS = 4  # rejects trivially short "quotes" such as "a" or ""


def normalise_ws(text: str) -> str:
    """Collapse all whitespace runs to a single space and strip the ends."""
    return _WS.sub(" ", text or "").strip()


def verify_quote(quote: str | None, record_text: str) -> bool:
    """True iff `quote` (after whitespace normalisation) occurs verbatim in `record_text`."""
    if not isinstance(quote, str):
        return False
    q = normalise_ws(quote)
    if len(q) < MIN_QUOTE_CHARS:
        return False
    return q in normalise_ws(record_text)


def _trunc(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + " [...]"


def record_text(study: dict, max_desc: int = 3000, max_elig: int = 1200) -> str:
    """Render the model-facing text of a ClinicalTrials.gov v2 study record.

    Includes: official title, brief summary, detailed description, interventions, conditions,
    phase, eligibility and primary outcomes (long fields truncated). Excludes sponsor-free-text
    keywords and anything not in the registry record.
    """
    ps = study["protocolSection"]
    idm = ps.get("identificationModule", {})
    desc = ps.get("descriptionModule", {})
    design = ps.get("designModule", {})
    arms = ps.get("armsInterventionsModule", {})
    cond = ps.get("conditionsModule", {})
    elig = ps.get("eligibilityModule", {})
    outc = ps.get("outcomesModule", {})
    lines = [
        f"NCT ID: {idm.get('nctId', '')}",
        f"Official title: {idm.get('officialTitle') or idm.get('briefTitle', '')}",
        f"Phase: {', '.join(design.get('phases', [])) or 'NA'}",
        f"Conditions: {'; '.join(cond.get('conditions', []))}",
        "Interventions:",
    ]
    for iv in arms.get("interventions", []):
        other = iv.get("otherNames", [])
        lines.append(f"- {iv.get('type', '')}: {iv.get('name', '')}"
                     + (f" (other names: {', '.join(other)})" if other else "")
                     + (f". {_trunc(normalise_ws(iv.get('description', '')), 400)}" if iv.get("description") else ""))
    lines.append(f"Brief summary: {normalise_ws(desc.get('briefSummary', ''))}")
    if desc.get("detailedDescription"):
        lines.append(f"Detailed description: {_trunc(normalise_ws(desc['detailedDescription']), max_desc)}")
    for o in outc.get("primaryOutcomes", [])[:5]:
        lines.append(f"Primary outcome: {normalise_ws(o.get('measure', ''))}")
    if elig.get("eligibilityCriteria"):
        lines.append(f"Eligibility: {_trunc(normalise_ws(elig['eligibilityCriteria']), max_elig)}")
    return "\n".join(lines)


SECTION_A = "### SECTION A - TRIAL AND INVESTIGATIONAL AGENT"
SECTION_B = ("### SECTION B - ELIGIBILITY AND OUTCOMES (who is enrolled and what is measured; "
             "this is NOT evidence about the drug's target or type)")


def record_sections(study: dict) -> tuple[str, str]:
    """Split the v2 record text into (A: title/phase/conditions/interventions/summary/description,
    B: primary outcomes + eligibility). Used by prompt v3 and section-aware verification."""
    lines = record_text(study).split("\n")
    a = [l for l in lines if not l.startswith(("Primary outcome:", "Eligibility:"))]
    b = [l for l in lines if l.startswith(("Primary outcome:", "Eligibility:"))]
    return "\n".join(a), "\n".join(b)


def record_text_v3(study: dict) -> str:
    """Model-facing record for prompt v3: same content as record_text, in two labelled sections."""
    a, b = record_sections(study)
    return f"{SECTION_A}\n{a}\n{SECTION_B}\n{b}"


def verify_quote_in_section_a(quote: str | None, study: dict) -> bool:
    """Section-aware check: the quote must be an exact substring of Section A (agent/trial description)."""
    return verify_quote(quote, record_sections(study)[0])


SECTION_C = ("### SECTION C - CHEMBL MECHANISM RECORD (curated drug database; matched by exact drug name from the "
             "interventions above; may be empty or incomplete)")


def record_text_v4(study: dict, chembl_text: str) -> str:
    """Prompt v4 record: v3 sections A and B plus SECTION C with the trial's ChEMBL mechanism lines."""
    return f"{record_text_v3(study)}\n{SECTION_C}\n{chembl_text}"


def verify_quote_in_a_or_c(quote: str | None, study: dict, chembl_text: str) -> bool:
    """v4 check for mechanism fields: exact substring of Section A (trial/agent) or Section C (ChEMBL)."""
    return verify_quote(quote, record_sections(study)[0]) or verify_quote(quote, chembl_text)
