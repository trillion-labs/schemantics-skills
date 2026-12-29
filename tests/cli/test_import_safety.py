"""Review C2: an import must never replace a drawing that is already in the plant."""

import subprocess
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.model.plant import Plant

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "plant"
    main(["init", "Demo", "--root", str(r)])
    return r


def imp(root, drawing, unit="a47"):
    return main(["import-dexpi", str(REF), "--unit", unit, "--drawing", drawing, "--root", str(root)])


def tags(root):
    return subprocess.run(["git", "tag"], cwd=root, capture_output=True, text=True).stdout.split()


def test_korean_drawing_numbers_get_their_own_sheets(root):
    assert imp(root, "P-101 냉각") == 0
    main(["change", "set-attribute", "P4711", "name", "Cooling pump", "--root", str(root)])
    assert imp(root, "P-101 가열") == 0
    plant = Plant.load(root)
    assert sorted(s["sheet"]["drawing_number"] for s in plant.sheets.values()) == ["P-101 가열", "P-101 냉각"]
    cooling = next(s for s in plant.sheets.values() if s["sheet"]["drawing_number"] == "P-101 냉각")
    assert any(i.get("name") == "Cooling pump" for i in cooling["items"])  # the unsaved edit survived
    assert {"P-101-냉각/rev-0", "P-101-가열/rev-0"} <= set(tags(root))


def test_korean_only_drawing_number_imports(root):
    assert imp(root, "냉각수계통도", unit="냉각") == 0
    (rel,) = Plant.load(root).sheets
    assert "냉각수계통도" in rel and "냉각" in rel
    assert "냉각수계통도/rev-0" in tags(root)


def test_importing_the_same_drawing_again_is_refused(root, capsys):
    imp(root, "123/A93")
    main(["change", "set-attribute", "P4711", "name", "Feed pump", "--root", str(root)])
    sheet = next((root / "units").rglob("*.plant.yaml"))
    before = sheet.read_bytes()
    capsys.readouterr()
    assert imp(root, "123/A93") == 1
    assert "already in this plant" in capsys.readouterr().out
    assert sheet.read_bytes() == before


def test_drawing_numbers_that_collide_are_refused_before_saving(root, capsys):
    imp(root, "P 101")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout
    assert imp(root, "P-101", unit="other") == 1
    assert subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout == head
    assert "Traceback" not in capsys.readouterr().out
