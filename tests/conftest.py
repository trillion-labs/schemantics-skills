"""Shared fixtures: a small valid plant written to a temp folder."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml


def U(n: int) -> str:
    """Deterministic valid ULID for fixtures."""
    return "01JF3K" + str(n).rjust(20, "0")


PROV = {"source": "manual"}


def minimal_sheet(drawing: str = "PID-100", base: int = 0) -> dict:
    b = base
    return {
        "schema_version": 1,
        "sheet": {
            "uid": U(b + 1),
            "drawing_number": drawing,
            "title": "Feed tank",
            "revisions": [{"rev": "0", "date": "2026-12-01", "status": "as-built"}],
            "source": {"kind": "scan", "file": f"drawings/{drawing}.png"},
        },
        "items": [
            {
                "uid": U(b + 2),
                "kind": "equipment",
                "class": "Tank",
                "tag": "TK-100",
                "position": {"bbox": [0.1, 0.3, 0.25, 0.6]},
                "provenance": PROV,
            },
            {
                "uid": U(b + 3),
                "kind": "piping_component",
                "class": "BallValve",
                "tag": "XV-117",
                "position": {"bbox": [0.4, 0.4, 0.42, 0.42]},
                "provenance": PROV,
            },
            {
                "uid": U(b + 4),
                "kind": "piping_component",
                "class": "GateValve",
                "tag": None,
                "position": {"bbox": [0.5, 0.4, 0.52, 0.42]},
                "provenance": PROV,
            },
            {
                "uid": U(b + 5),
                "kind": "instrument",
                "class": "ProcessInstrumentationFunction",
                "tag": "LT-200",
                "location": "field",
                "measures": {"item": U(b + 2)},
                "position": {"bbox": [0.12, 0.2, 0.15, 0.24]},
                "provenance": PROV,
            },
        ],
        "lines": [
            {
                "uid": U(b + 6),
                "line_number": '4"-PW-001',
                "from": {"item": U(b + 2)},
                "to": {"boundary": U(b + 7)},
                "path": [U(b + 3), U(b + 4)],
                "flow_direction": "shown",
                "provenance": PROV,
            },
        ],
        "signals": [],
        "loops": [],
        "connectors": [],
        "boundaries": [{"uid": U(b + 7), "name": "TO PROCESS", "direction": "sink"}],
    }


def index_for(sheets: list[str], name: str = "Demo") -> dict:
    return {
        "schema_version": 1,
        "plant": {"uid": U(9999), "name": name},
        "units": [{"id": "u", "name": "Unit", "sheets": sheets}],
    }


def write_plant(root: Path, sheets: dict[str, dict]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "plant.yaml").write_text(yaml.safe_dump(index_for(list(sheets)), sort_keys=False))
    for rel, sheet in sheets.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(sheet, sort_keys=False, allow_unicode=True))
    return root


@pytest.fixture
def sheet() -> dict:
    return minimal_sheet()


@pytest.fixture
def plant_root(tmp_path, sheet) -> Path:
    return write_plant(tmp_path / "plant", {"units/u/a.plant.yaml": sheet})


@pytest.fixture
def clone():
    return copy.deepcopy
