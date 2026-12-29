"""Review I6: duplicate tags must not get stuck; the same tag on two drawings is allowed and addressable."""

import copy
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.model.plant import AmbiguousRef, Plant
from schemantics_skills.model.validate import validate
from tests.conftest import minimal_sheet

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture
def plant(tmp_path):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "a47", "--root", str(root)])
    return root


def test_duplicate_tag_on_one_drawing_is_refused(plant, capsys):
    sheet = next((plant / "units").rglob("*.plant.yaml"))
    before = sheet.read_bytes()
    capsys.readouterr()
    assert (
        main(
            [
                "change",
                "add-item",
                "--class",
                "Tank",
                "--kind",
                "equipment",
                "--tag",
                "H-1007",
                "--near",
                "H1007",
                "--root",
                str(plant),
            ]
        )
        == 1
    )
    assert "H-1007" in capsys.readouterr().out
    assert sheet.read_bytes() == before


def test_validate_flags_duplicate_tags_on_one_drawing():
    s = minimal_sheet()
    twin = copy.deepcopy(s["items"][0])
    twin["uid"] = "01JF3K00000000000000000099"
    twin["position"]["bbox"] = [0.6, 0.6, 0.7, 0.7]
    s["items"].append(twin)
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
    }
    issues = validate(Plant(index=index, sheets={"units/u/a.plant.yaml": s}))
    assert any(i.rule == "R9" and "TK-100" in i.message for i in issues)


def test_repeated_piping_component_numbers_are_allowed(plant):
    assert validate(Plant.load(plant)) == []  # the DEXPI reference repeats fitting numbers C1..C4


def test_same_tag_on_two_drawings_is_named_by_drawing():
    a, b = minimal_sheet("PID-100"), minimal_sheet("PID-200", base=100)
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml", "units/u/b.plant.yaml"]}],
    }
    plant = Plant(index=index, sheets={"units/u/a.plant.yaml": a, "units/u/b.plant.yaml": b})
    with pytest.raises(AmbiguousRef) as e:
        plant.resolve("tk 100")
    assert "PID-100" in str(e.value) and "PID-200" in str(e.value)
    assert plant.resolve("PID-200:TK-100") == b["items"][0]["uid"]
    assert plant.resolve("pid-100 : tk100") == a["items"][0]["uid"]
