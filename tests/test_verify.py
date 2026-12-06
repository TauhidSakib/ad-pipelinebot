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
