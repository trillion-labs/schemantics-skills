"""The plant's own tag format: Check flags tags that break it; validate rejects a broken pattern."""

import copy

import pytest

from schemantics_skills.model.check import check_plant
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from tests.conftest import U, minimal_sheet

FORMAT = {
    "equipment": [r"[A-Z]{1,3}-\d{3}"],
    "valve": [r"[A-Z]{2,3}-\d{3}"],
    "instrument": [r"[A-Z]{2,4}-\d{3}[A-Z]?"],
    "line": [r'\d+"-[A-Z]+-\d+'],
}


def plant_of(sheet, tag_format=None):
    index = {
        "schema_version": 1,
        "plant": {"uid": U(9999), "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
    }
    if tag_format is not None:
        index["tag_format"] = tag_format
    return Plant(index=index, sheets={"units/u/a.plant.yaml": sheet})


def tag_problems(plant):
    return [p for p in check_plant(plant) if p["rule"] == "tag_format"]


@pytest.fixture
def sheet():
    s = copy.deepcopy(minimal_sheet())
    s["lines"][0]["line_number"] = '4"-P-101'
    return s


def test_no_format_means_no_tag_format_warnings(sheet):
    sheet["items"][1]["tag"] = "anything goes"
    assert tag_problems(plant_of(sheet)) == []


def test_tags_that_follow_the_format_pass(sheet):
    assert tag_problems(plant_of(sheet, FORMAT)) == []


def test_a_tag_that_breaks_the_format_warns_once_with_the_expected_pattern(sheet):
    lt = next(i for i in sheet["items"] if i["tag"] == "LT-200")
    lt["tag"] = "LT200"
    (p,) = tag_problems(plant_of(sheet, FORMAT))
    assert p["severity"] == "warning" and p["uid"] == lt["uid"]
    assert "LT200" in p["message"] and FORMAT["instrument"][0] in p["message"]


def test_line_numbers_are_checked_against_the_line_format(sheet):
    sheet["lines"][0]["line_number"] = "P101"
    (p,) = tag_problems(plant_of(sheet, FORMAT))
    assert p["uid"] == sheet["lines"][0]["uid"]


def test_kinds_without_a_pattern_are_not_checked(sheet):
    sheet["items"][0]["tag"] = "tank one"
    assert tag_problems(plant_of(sheet, {"instrument": FORMAT["instrument"]})) == []


def test_validate_reports_a_broken_pattern(sheet):
    issues = validate(plant_of(sheet, {"instrument": ["[A-Z"]}))
    assert [i.rule for i in issues] == ["tag_format"]
    assert "instrument" in issues[0].message and issues[0].path == "plant.yaml"


def test_validate_accepts_a_good_format(sheet):
    assert validate(plant_of(sheet, FORMAT)) == []


def test_change_tag_format_sets_and_clears_the_plant_rules(plant_root, capsys):
    import yaml

    from schemantics_skills.cli import main

    assert main(["change", "tag-format", "instrument", r"[A-Z]{2}-\d{3}", "--root", str(plant_root)]) == 0
    assert yaml.safe_load((plant_root / "plant.yaml").read_text())["tag_format"] == {"instrument": [r"[A-Z]{2}-\d{3}"]}
    assert main(["change", "tag-format", "instrument", "--clear", "--root", str(plant_root)]) == 0
    assert "tag_format" not in yaml.safe_load((plant_root / "plant.yaml").read_text())


def test_change_tag_format_refuses_a_broken_pattern(plant_root, capsys):
    from schemantics_skills.cli import main

    before = (plant_root / "plant.yaml").read_text()
    assert main(["change", "tag-format", "line", "[0-9", "--root", str(plant_root)]) == 1
    assert "not a valid pattern" in capsys.readouterr().out
    assert (plant_root / "plant.yaml").read_text() == before
