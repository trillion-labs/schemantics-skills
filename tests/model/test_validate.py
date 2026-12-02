import pytest

from schemantics.model.plant import Plant
from schemantics.model.validate import validate
from tests.conftest import U, minimal_sheet, write_plant


def rules(plant):
    return [i.rule for i in validate(plant)]


def test_minimal_plant_is_valid(plant_root):
    assert validate(Plant.load(plant_root)) == []


def test_schema_error_reported(tmp_path, sheet):
    del sheet["items"][0]["position"]
    issues = validate(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))
    assert [i.rule for i in issues] == ["schema"]
    assert issues[0].path == "units/u/a.plant.yaml"


def test_rule1_duplicate_uid_reports_both_paths(tmp_path, sheet, clone):
    root = write_plant(tmp_path, {"units/u/a.plant.yaml": sheet, "units/u/b.plant.yaml": clone(sheet)})
    issues = [i for i in validate(Plant.load(root)) if i.rule == "R1"]
    assert issues, "copied sheet must be reported"
    assert "units/u/a.plant.yaml" in issues[0].message and "units/u/b.plant.yaml" in issues[0].message


def test_rule2_path_must_hold_piping_components(tmp_path, sheet):
    sheet["lines"][0]["path"].append(U(2))  # the tank
    assert "R2" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule2_after_must_be_in_line_path(tmp_path, sheet):
    sheet["lines"].append(
        {
            "uid": U(50),
            "from": {"line": U(6), "after": U(5)},
            "to": {"boundary": U(7)},
            "path": [],
            "flow_direction": "shown",
            "provenance": {"source": "manual"},
        }
    )
    assert "R2" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule2_signal_end_must_be_item(tmp_path, sheet):
    sheet["signals"].append(
        {
            "uid": U(51),
            "from": U(5),
            "to": U(6),
            "type": "electrical",
            "purpose": "trip",
            "provenance": {"source": "manual"},
        }
    )
    assert "R2" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule3_component_in_two_paths(tmp_path, sheet):
    sheet["lines"].append(
        {
            "uid": U(52),
            "from": {"item": U(2)},
            "to": {"boundary": U(7)},
            "path": [U(3)],
            "flow_direction": "shown",
            "provenance": {"source": "manual"},
        }
    )
    assert "R3" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule4_bbox_order(tmp_path, sheet):
    sheet["items"][0]["position"]["bbox"] = [0.3, 0.3, 0.2, 0.6]
    assert "R4" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


@pytest.mark.xfail(reason="needs Task 4 vendored metamodel", strict=True)
def test_rule5_class_kind_mismatch(tmp_path, sheet):
    sheet["items"][0]["class"] = "BallValve"  # equipment kind with a valve class
    assert "R5" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule6_out_connector_needs_one_line(tmp_path, sheet):
    sheet["connectors"].append({"uid": U(53), "direction": "out", "other_sheet": "PID-200"})
    assert "R6" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule7_loop_role_kind(tmp_path, sheet):
    sheet["loops"].append(
        {"uid": U(54), "name": "L-200", "kind": "monitoring", "members": [{"uid": U(2), "role": "sensor"}]}
    )  # tank as sensor
    assert "R7" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_rule8_revisions_order(tmp_path, sheet):
    sheet["sheet"]["revisions"].append({"rev": "1", "date": "2026-11-01", "status": "issued-for-review"})
    assert "R8" in rules(Plant.load(write_plant(tmp_path, {"units/u/a.plant.yaml": sheet})))


def test_two_valid_sheets_ok(tmp_path):
    root = write_plant(
        tmp_path,
        {"units/u/a.plant.yaml": minimal_sheet("PID-100", 0), "units/u/b.plant.yaml": minimal_sheet("PID-200", 100)},
    )
    assert validate(Plant.load(root)) == []
