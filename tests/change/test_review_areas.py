"""Marking areas of a drawing reviewed or unreadable, so gaps aren't mistaken for 'nothing there'."""

import json

import pytest
import yaml

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from tests.conftest import minimal_sheet, write_plant


@pytest.fixture
def root(tmp_path):
    return write_plant(tmp_path / "plant", {"units/u/a.plant.yaml": minimal_sheet()})


def mark(root, box, state, *extra):
    return main(["change", "mark-area", "--bbox", box, "--state", state, "--by", "J. Kim", *extra, "--root", str(root)])


def problems(root, capsys, rule):
    capsys.readouterr()
    main(["check", "--root", str(root), "--json"])
    return [p for p in json.loads(capsys.readouterr().out)["problems"] if p["rule"] == rule]


def areas(root):
    (s,) = Plant.load(root).sheets.values()
    return s.get("review_areas") or []


def test_reviewed_areas_are_saved_and_counted_once_where_they_overlap(root, capsys):
    assert mark(root, "0,0,0.5,0.5", "reviewed") == 0
    assert mark(root, "0.25,0,0.75,0.5", "reviewed") == 0  # overlaps the first by half
    (a, b) = areas(root)
    assert a["state"] == "reviewed" and a["by"] == "J. Kim" and a["at"] and a["bbox"] == [0, 0, 0.5, 0.5]
    (p,) = problems(root, capsys, "review_progress")
    assert p["severity"] == "info" and "38% of the drawing marked reviewed" in p["message"]  # 0.375 of the sheet


def test_an_unreadable_area_is_a_warning_with_its_note(root, capsys):
    assert mark(root, "0.6,0.6,0.8,0.7", "unreadable", "--note", "coffee stain over the valve tags") == 0
    (p,) = problems(root, capsys, "unreadable_area")
    assert p["severity"] == "warning" and "coffee stain" in p["message"] and p["uid"] == areas(root)[0]["uid"]


def test_unmark_removes_the_area(root, capsys):
    mark(root, "0.6,0.6,0.8,0.7", "unreadable")
    uid = areas(root)[0]["uid"]
    assert main(["change", "unmark-area", uid, "--root", str(root)]) == 0
    assert areas(root) == []
    assert problems(root, capsys, "unreadable_area") == []
    assert main(["change", "unmark-area", uid, "--root", str(root)]) == 1


def test_no_marks_means_no_review_notes(root, capsys):
    assert problems(root, capsys, "review_progress") == problems(root, capsys, "unreadable_area") == []


@pytest.mark.parametrize("box", ["0.5,0.5,0.4,0.6", "0,0,1.2,0.5", "0,0,0.5"])
def test_a_bad_box_is_refused(root, capsys, box):
    assert mark(root, box, "reviewed") == 1
    assert areas(root) == []


def test_validate_rejects_an_inverted_area_written_by_hand(root):
    path = root / "units/u/a.plant.yaml"
    sheet = yaml.safe_load(path.read_text())
    sheet["review_areas"] = [
        {"uid": "01JF3K00000000000000009999", "bbox": [0.5, 0.5, 0.4, 0.6], "state": "reviewed", "by": "x", "at": "t"}
    ]
    path.write_text(yaml.safe_dump(sheet))
    assert any("inverted" in i.message for i in validate(Plant.load(root)))
