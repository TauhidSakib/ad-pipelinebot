import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hybrid import Retriever, aliases, amyloid_rule  # noqa: E402


import pytest  # noqa: E402

GOLD = Path(__file__).resolve().parents[1] / "data/gold"


@pytest.mark.skipif(not (GOLD / "gold_2025_agent_trial.csv").exists(), reason="gold sets not built: run `make gold-source gold`")
def test_retriever_uses_only_earlier_reports():
    r = Retriever([2023, 2024, 2025])
    assert r.rows.year.max() <= 2025 and r.rows.year.min() >= 2023
    assert "(report 2026)" not in r.examples("anti-amyloid monoclonal antibody", k=20)


def test_aliases_split_code_names():
    assert {"lecanemab", "ban2401"} <= aliases("Lecanemab (BAN2401)")
    assert not aliases("Placebo")


def test_amyloid_rule():
    assert amyloid_rule("Amyloid beta", "Drug X 10 mg oral") == "ABSTAIN"
    assert amyloid_rule("Amyloid beta", "monoclonal antibody against amyloid-beta") == "Amyloid beta"
    assert amyloid_rule("Tau", "anything") == "Tau"
