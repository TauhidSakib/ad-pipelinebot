"""Label schema loaded from data/gold/schema.json (definitions quoted from the 2025 report)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "data/gold/schema.json"
FIELDS = ("phase", "therapeutic_purpose", "molecule_type", "cadro")


@dataclass(frozen=True)
class Field:
    """One labelled field: allowed labels and its definition text from the paper."""
    name: str
    labels: tuple[str, ...]
    definition: str


def load_schema(path: Path = SCHEMA_PATH) -> dict[str, Field]:
    """Load and validate the schema; raises ValueError on a malformed file."""
    raw = json.loads(Path(path).read_text())
    out: dict[str, Field] = {}
    for name in FIELDS:
        f = raw["fields"].get(name)
        if f is None:
            raise ValueError(f"schema missing field {name!r}")
        labels = tuple(f["labels"])
        if not labels or len(set(labels)) != len(labels):
            raise ValueError(f"field {name!r} has empty or duplicate labels")
        out[name] = Field(name, labels, f["definition"])
    return out


def normalise_label(field: Field, value: str) -> str | None:
    """Map a model output onto an allowed label (case/space-insensitive); None if not allowed."""
    key = " ".join(str(value).lower().split())
    for lab in field.labels:
        if " ".join(lab.lower().split()) == key:
            return lab
    return None
