import json
import sys
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from schema import FIELDS, load_schema, normalise_label


def test_loads_all_fields():
    s = load_schema()
    assert set(s) == set(FIELDS)
    assert len(s["cadro"].labels) == 20
    assert "Amyloid beta" in s["cadro"].labels


GOLD = Path(__file__).resolve().parents[1] / "data/gold"


@pytest.mark.skipif(not (GOLD / "gold_2025.csv").exists(), reason="gold sets not built: run `make gold-source gold`")
def test_gold_labels_are_in_schema():
    import pandas as pd
    s = load_schema()
    for year in (2023, 2024, 2025, 2026):
        gold = pd.read_csv(Path(__file__).resolve().parents[1] / f"data/gold/gold_{year}.csv", keep_default_na=False)
        for f in FIELDS:
            for v in gold[f]:
                for part in (v[6:].split(" | ") if v.startswith("MULTI:") else [v]):
                    assert part in ("", "NA") or part in s[f].labels, (year, f, part)


def test_normalise_label():
    c = load_schema()["cadro"]
    assert normalise_label(c, "  amyloid   BETA ") == "Amyloid beta"
    assert normalise_label(c, "Unicorns") is None


def test_rejects_duplicate_labels(tmp_path):
    raw = json.loads(Path(__file__).resolve().parents[1].joinpath("data/gold/schema.json").read_text())
    raw["fields"]["phase"]["labels"] = ["Phase 1", "Phase 1"]
    p = tmp_path / "s.json"
    p.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        load_schema(p)
