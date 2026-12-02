"""Check: lint-style rules over a drawing, named like Schemantics' own checks."""

import copy
from pathlib import Path

import pytest

from schemantics.cli import main
from schemantics.model.check import check_plant
from schemantics.model.plant import Plant
from tests.conftest import U, minimal_sheet

REF = Path(__file__).resolve().parents[1] / "fixtures" / "dexpi" / "reference_pid.xml"


def plant_of(*sheets):
    rels = [f"units/u/{i}.plant.yaml" for i in range(len(sheets))]
    index = {
        "schema_version": 1,
        "plant": {"uid": U(9999), "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": rels}],
    }
    return Plant(index=index, sheets=dict(zip(rels, sheets)))


def rules(problems, uid=None):
    return {p["rule"] for p in problems if uid is None or p["uid"] == uid}


@pytest.fixture
def sheet():
    return copy.deepcopy(minimal_sheet())


def test_clean_sheet_has_no_errors(sheet):
    assert not [p for p in check_plant(plant_of(sheet)) if p["severity"] == "error"]


def test_broken_reference(sheet):
    sheet["lines"][0]["path"].append(U(4242))
    assert "broken_reference" in rules(check_plant(plant_of(sheet)))


def test_missing_tag_on_equipment(sheet):
    eq = next(i for i in sheet["items"] if i["kind"] == "equipment")
    eq["tag"] = None
    assert "missing_tag" in rules(check_plant(plant_of(sheet)), eq["uid"])


def test_unconnected_nozzle(sheet):
    eq = next(i for i in sheet["items"] if i["kind"] == "equipment")
    eq["nozzles"] = [{"uid": U(777), "name": "N9"}]
    assert "unconnected_nozzle" in rules(check_plant(plant_of(sheet)), U(777))


def test_unconfirmed_items_from_a_scan(sheet):
    item = sheet["items"][0]
    item["provenance"] = {"source": "claude-vision", "confidence": 0.6}
    assert "unconfirmed" in rules(check_plant(plant_of(sheet)), item["uid"])
    item["provenance"]["review"] = "confirmed"
    assert "unconfirmed" not in rules(check_plant(plant_of(sheet)), item["uid"])


def test_trip_without_target(sheet):
    inst = next(i for i in sheet["items"] if i["kind"] == "instrument")
    eq = next(i for i in sheet["items"] if i["kind"] == "equipment")
    sheet["signals"].append(
        {
            "uid": U(555),
            "from": inst["uid"],
            "to": eq["uid"],
            "type": "electrical",
            "purpose": "trip",
            "provenance": {"source": "manual"},
        }
    )
    assert "trip_without_target" in rules(check_plant(plant_of(sheet)), U(555))


def test_unpaired_offpage(sheet):
    sheet["connectors"].append(
        {"uid": U(600), "direction": "out", "name": "to PID-999", "other_sheet": "PID-999", "line_number": "L-9"}
    )
    (p,) = [p for p in check_plant(plant_of(sheet)) if p["uid"] == U(600)]
    assert p["rule"] == "unpaired_offpage" and p["severity"] == "warning"  # that drawing is not imported yet
    other = copy.deepcopy(minimal_sheet("PID-999", base=200))
    (p,) = [p for p in check_plant(plant_of(sheet, other)) if p["uid"] == U(600)]
    assert p["severity"] == "error"  # it is, and has no matching connector


def test_every_problem_names_rule_severity_and_place(sheet):
    sheet["lines"][0]["path"].append(U(4242))
    for p in check_plant(plant_of(sheet)):
        assert p["severity"] in ("error", "warning", "info") and p["message"] and p["sheet"]


def test_cli_check_reference_drawing(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "a47", "--root", str(root)])
    capsys.readouterr()
    assert main(["check", "--root", str(root)]) == 0  # warnings only
    out = capsys.readouterr().out
    assert "0 errors" in out


def test_cli_check_marks_what_a_change_introduced(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "a47", "--root", str(root)])
    main(["change", "add-item", "--class", "Tank", "--kind", "equipment", "--near", "T4750", "--root", str(root)])
    capsys.readouterr()
    main(["check", "--root", str(root), "--json"])
    import json

    data = json.loads(capsys.readouterr().out)
    new = [p for p in data["problems"] if p["new"]]
    assert any(p["rule"] == "missing_tag" for p in new)
    assert all(not p["new"] for p in data["problems"] if p["rule"] == "valve_position_unknown")
