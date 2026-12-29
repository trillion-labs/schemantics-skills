"""Check: lint-style rules over a drawing, named like Schemantics' own checks."""

import copy
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.model.check import check_change, check_plant
from schemantics_skills.model.plant import Plant
from tests.conftest import U, minimal_sheet

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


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


def trip(uid, frm, to):
    return {
        "uid": U(uid),
        "from": frm,
        "to": to,
        "type": "electrical",
        "purpose": "trip",
        "provenance": {"source": "manual"},
    }


def instrument(uid, tag):
    return {
        "uid": U(uid),
        "kind": "instrument",
        "class": "ProcessInstrumentationFunction",
        "tag": tag,
        "location": "field",
        "position": {"bbox": [0.6, 0.6, 0.62, 0.62]},
        "provenance": {"source": "manual"},
    }


def by_tag(sheet, tag):
    return next(i for i in sheet["items"] if i.get("tag") == tag)


def test_trip_without_target(sheet):
    lt = by_tag(sheet, "LT-200")
    sheet["items"].append(instrument(556, "UY-200"))
    sheet["signals"].append(trip(555, lt["uid"], U(556)))  # ends at a relay that drives nothing
    assert "trip_without_target" in rules(check_plant(plant_of(sheet)), U(555))


def test_trip_that_stops_a_pump_is_fine(sheet):
    sheet["items"].append({"uid": U(557), "kind": "equipment", "class": "CentrifugalPump", "tag": "P-101"})
    sheet["signals"].append(trip(555, by_tag(sheet, "LT-200")["uid"], U(557)))
    assert "trip_without_target" not in rules(check_plant(plant_of(sheet)))


def remove_item(sheet, uid):
    """What `change remove` does: the item goes, with its signals and loop memberships."""
    after = copy.deepcopy(sheet)
    after["items"] = [i for i in after["items"] if i["uid"] != uid]
    after["signals"] = [s for s in after["signals"] if uid not in (s["from"], s["to"])]
    for lp in after["loops"]:
        lp["members"] = [m for m in lp["members"] if m["uid"] != uid]
    after["loops"] = [lp for lp in after["loops"] if lp["members"]]
    return after


@pytest.fixture
def tripped(sheet):
    """LT-200 trips XV-117 through relay UY-200."""
    sheet["items"].append(instrument(556, "UY-200"))
    sheet["signals"] += [
        trip(555, by_tag(sheet, "LT-200")["uid"], U(556)),
        trip(558, U(556), by_tag(sheet, "XV-117")["uid"]),
    ]
    return sheet


def test_interlock_broken_when_the_trip_valve_is_removed(tripped):
    after = remove_item(tripped, by_tag(tripped, "XV-117")["uid"])
    (p,) = [p for p in check_change(plant_of(tripped), plant_of(after)) if p["rule"] == "interlock_broken"]
    assert p["severity"] == "error" and p["uid"] == by_tag(tripped, "LT-200")["uid"]
    assert "XV-117" in p["message"]


def test_interlock_broken_when_a_relay_is_removed(tripped):
    after = remove_item(tripped, U(556))
    assert "interlock_broken" in rules(check_change(plant_of(tripped), plant_of(after)))


def test_interlock_kept_when_the_trip_valve_is_replaced(tripped):
    after = remove_item(tripped, by_tag(tripped, "XV-117")["uid"])
    after["items"].append({"uid": U(559), "kind": "piping_component", "class": "BallValve", "tag": "XV-118"})
    after["signals"].append(trip(560, U(556), U(559)))
    assert not check_change(plant_of(tripped), plant_of(after))


def test_unchanged_plant_has_no_change_problems(tripped):
    assert not check_change(plant_of(tripped), plant_of(copy.deepcopy(tripped)))


@pytest.fixture
def looped(sheet):
    """Level control loop: LT-200 (sensor) -> LIC-200 (controller) -> XV-117 (final element), LI-200 readout."""
    sheet["items"] += [instrument(561, "LIC-200"), instrument(562, "LI-200")]
    members = [
        (by_tag(sheet, "LT-200")["uid"], "sensor"),
        (U(561), "controller"),
        (by_tag(sheet, "XV-117")["uid"], "final-element"),
        (U(562), "readout"),
    ]
    sheet["loops"].append(
        {"uid": U(563), "name": "L-200", "kind": "control", "members": [{"uid": u, "role": r} for u, r in members]}
    )
    return sheet


def test_loop_broken_when_its_controller_is_removed(looped):
    after = remove_item(looped, U(561))
    (p,) = [p for p in check_change(plant_of(looped), plant_of(after)) if p["rule"] == "loop_broken"]
    assert p["severity"] == "error" and p["uid"] == U(563) and "LIC-200" in p["message"]


def test_loop_broken_when_its_only_member_left_is_removed(looped):
    after = copy.deepcopy(looped)
    after["loops"] = []
    assert "loop_broken" in rules(check_change(plant_of(looped), plant_of(after)), U(563))


def test_loop_with_an_old_dangling_member_is_not_blamed_on_the_change(looped):
    looped["loops"][0]["members"].append({"uid": U(4242), "role": "switch"})  # already broken before the change
    assert not check_change(plant_of(looped), plant_of(copy.deepcopy(looped)))


def test_loop_not_broken_by_removing_a_readout(looped):
    after = remove_item(looped, U(562))
    assert "loop_broken" not in rules(check_change(plant_of(looped), plant_of(after)))


def test_loop_not_broken_when_its_sensor_is_replaced(looped):
    after = remove_item(looped, by_tag(looped, "LT-200")["uid"])
    after["items"].append(instrument(564, "LT-201"))
    after["loops"][0]["members"].append({"uid": U(564), "role": "sensor"})
    assert "loop_broken" not in rules(check_change(plant_of(looped), plant_of(after)))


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


def test_cli_check_flags_a_removed_trip_valve(tmp_path, tripped, capsys):
    import json
    import subprocess

    from tests.conftest import write_plant

    root = write_plant(tmp_path / "plant", {"units/u/a.plant.yaml": tripped})
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "rev 0"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    main(["change", "remove", "XV-117", "--root", str(root)])
    capsys.readouterr()
    assert main(["check", "--root", str(root), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert any(p["rule"] == "interlock_broken" and p["new"] for p in data["problems"])


def test_read_coverage_says_what_a_scan_read_contains(sheet):
    sheet["sheet"]["source"] = {"kind": "scan", "file": "drawings/PID-100.png"}
    problems = check_plant(plant_of(sheet))
    (cov,) = [p for p in problems if p["rule"] == "read_coverage"]
    assert cov["severity"] == "info" and cov["uid"] == sheet["sheet"]["uid"]
    assert "1 instruments" in cov["message"] and "2 valves" in cov["message"] and "0 signal lines" in cov["message"]
    assert {"no_signals_read", "no_line_sizes_read"} <= rules(problems)


def test_read_coverage_quiet_when_signals_and_sizes_were_read(sheet):
    sheet["sheet"]["source"] = {"kind": "pdf", "file": "drawings/PID-100.pdf"}
    sheet["lines"][0]["size"] = '4"'
    lt, xv = by_tag(sheet, "LT-200"), by_tag(sheet, "XV-117")
    sheet["signals"].append(trip(555, lt["uid"], xv["uid"]))
    assert not {"no_signals_read", "no_line_sizes_read"} & rules(check_plant(plant_of(sheet)))


def test_no_read_coverage_for_drawings_imported_from_dexpi(sheet):
    sheet["sheet"]["source"] = {"kind": "dexpi", "file": "drawings/PID-100.xml"}
    assert not {"read_coverage", "no_signals_read", "no_line_sizes_read"} & rules(check_plant(plant_of(sheet)))
