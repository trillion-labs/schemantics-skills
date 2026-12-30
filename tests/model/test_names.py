"""Every changed thing has a name an engineer can recognise, never an internal code."""

import re
from pathlib import Path

import pytest

from schemantics.change import ops
from schemantics.cli import main
from schemantics.model.names import labels
from schemantics.model.plant import Plant
from schemantics.model.repo import revise, unsaved_sheets
from schemantics.serve import plant_data, revision_data

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
CODE = re.compile(r"\b[0-9A-HJKMNP-TV-Z]{26}\b")


@pytest.fixture
def plant(tmp_path):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    return root


def changed(diff):
    added_removed = [o["uid"] for k in ("added", "removed") for lst in diff[k].values() for o in lst]
    return added_removed + [c["uid"] for c in diff["changed"]]


def test_every_kind_of_object_has_a_name(plant):
    names = labels(Plant.load(plant))
    p = Plant.load(plant)
    drawings = {s["sheet"]["uid"]: s["sheet"]["drawing_number"] for s in p.sheets.values()}
    assert set(names) == set(p.by_uid()) | set(drawings)
    assert all(names[u] == number for u, number in drawings.items())
    assert not [n for n in names.values() if CODE.search(n)]
    of = {t: names[u] for u, (_, t, _) in p.by_uid().items()}
    assert set(of) >= {"item", "line", "signal", "loop", "connector"}


def test_a_signal_is_named_by_its_ends_and_a_loop_by_its_name(plant):
    names = labels(Plant.load(plant)).values()
    assert "Signal HS-4750.01 → HV4750.01" in names or "Signal HS4750.01 → HV4750.01" in names
    assert "Loop L-4750.01" in names


def test_the_viewer_gets_names_for_everything_a_removal_changed(plant):
    ops.remove(plant, ref="HV4750.01")
    data = plant_data(plant)
    names = [data["names"][u] for u in changed(data["diff"])]
    assert "HV4750.01" in names and "Loop L-4750.01" in names
    assert [n for n in names if n.startswith("Signal ") and n.endswith("→ HV4750.01")]
    assert not [n for n in names if CODE.search(n)]


def test_the_viewer_knows_which_sheet_each_removed_thing_was_on(plant):
    signal = next(iter(Plant.load(plant).sheets.values()))["signals"][0]
    ops.remove(plant, ref=signal["uid"])
    data = plant_data(plant)
    assert data["removed_from"] == {signal["uid"]: next(iter(data["sheets"]))}


def test_a_saved_revision_has_the_names_too(plant):
    ops.remove(plant, ref="HV4750.01")
    revise(plant, unsaved_sheets(plant), "Remove the valve", accept="Test")
    data = revision_data(plant, next(iter(Plant.load(plant).sheets.values()))["sheet"]["uid"], "1")
    names = [data["names"][u] for u in changed(data["diff"])]
    assert "HV4750.01" in names and "Loop L-4750.01" in names
    assert not [n for n in names if CODE.search(n)]


def test_the_command_line_names_what_was_removed(plant, capsys):
    capsys.readouterr()
    assert main(["change", "remove", "HV4750.01", "--root", str(plant)]) == 0
    out = capsys.readouterr().out
    assert "removed HV4750.01" in out and "Loop L-4750.01" in out
    assert not CODE.search(out)
