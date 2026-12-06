import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from verify import normalise_ws, record_text, verify_quote

REC = "Official title: A Study of Drug X\nBrief summary: Drug X is a  monoclonal antibody\n targeting amyloid."


def test_exact_substring():
    assert verify_quote("monoclonal antibody targeting amyloid", REC)


def test_whitespace_only_normalisation():
    assert verify_quote("Drug X is a monoclonal   antibody", REC)


def test_case_and_wording_must_match():
    assert not verify_quote("Monoclonal Antibody", REC)
    assert not verify_quote("antibody against amyloid", REC)


def test_rejects_empty_short_and_non_string():
    for q in ["", "  ", "a", None, 42, ["x"]]:
        assert not verify_quote(q, REC)


def test_normalise_ws():
    assert normalise_ws("  a\n\tb  c ") == "a b c"


def test_record_text_contains_core_fields():
    study = {"protocolSection": {
        "identificationModule": {"nctId": "NCT00000001", "officialTitle": "T"},
        "designModule": {"phases": ["PHASE2", "PHASE3"]},
        "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Foo"}]},
        "descriptionModule": {"briefSummary": "S"}}}
    t = record_text(study)
    assert "NCT00000001" in t and "PHASE2, PHASE3" in t and "DRUG: Foo" in t
    assert verify_quote("Phase: PHASE2, PHASE3", t)


def _study():
    return {"protocolSection": {
        "identificationModule": {"nctId": "NCT00000002", "officialTitle": "Trial of Drug Z"},
        "designModule": {"phases": ["PHASE2"]},
        "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "Drug Z", "description": "an anti-tau antibody"}]},
        "descriptionModule": {"briefSummary": "Drug Z is tested."},
        "eligibilityModule": {"eligibilityCriteria": "Amyloid positivity by PET"},
        "outcomesModule": {"primaryOutcomes": [{"measure": "Change in CDR-SB"}]}}}


def test_sections_split_agent_from_eligibility():
    from verify import record_sections, record_text, record_text_v3, verify_quote_in_section_a
    a, b = record_sections(_study())
    assert "anti-tau antibody" in a and "Amyloid positivity" not in a
    assert "Amyloid positivity" in b and "CDR-SB" in b
    assert verify_quote_in_section_a("an anti-tau antibody", _study())
    assert not verify_quote_in_section_a("Amyloid positivity by PET", _study())  # eligibility is rejected
    v3 = record_text_v3(_study())
    assert "SECTION A" in v3 and "SECTION B" in v3
    # v3 has the same record lines as v2, only regrouped under section headers
    assert set(record_text(_study()).split("\n")) <= set(v3.split("\n"))


def test_v4_quotes_may_come_from_section_a_or_chembl_but_not_eligibility():
    from verify import record_text_v4, verify_quote_in_a_or_c
    chembl = "ChEMBL CHEMBL1 DRUG Z: mechanism of action: Microtubule-associated protein tau inhibitor; target: Tau"
    assert verify_quote_in_a_or_c("Microtubule-associated protein tau inhibitor", _study(), chembl)
    assert verify_quote_in_a_or_c("an anti-tau antibody", _study(), chembl)
    assert not verify_quote_in_a_or_c("Amyloid positivity by PET", _study(), chembl)
    assert "SECTION C" in record_text_v4(_study(), chembl)
