"""Items inside a marked area on the drawing are recorded with that subsystem."""

import json
import shutil
from pathlib import Path

from schemantics_skills.cli import main
from schemantics_skills.model.check import check_plant
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
AREAS = [
    {"id": "M1", "colour": "green", "bbox": [0.05, 0.25, 0.3, 0.7], "label": "SS-01 Feed"},
    {"id": "M2", "colour": "pink", "bbox": [0.55, 0.35, 0.75, 0.65], "label": ""},
]


def imported(tmp_path, areas=None):
    root, work = tmp_path / "plant", tmp_path / "work"
    main(["init", "Demo", "--root", str(root)])
    shutil.copytree(FIX, work)
    (work / "kg/graph.json").unlink()
    if areas is not None:
        (work / "pages/page_01").mkdir(parents=True)
        (work / "pages/page_01/markups.json").write_text(json.dumps({"page": 1, "areas": areas}))
    drawing = tmp_path / "mini.pdf"
    drawing.write_bytes(b"%PDF-1.4 fake")
    assert main(["import-pages", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    plant = Plant.load(root)
    items = {i.get("tag"): i for s in plant.sheets.values() for i in s["items"]}
    return plant, items


def test_items_get_the_subsystem_they_sit_in(tmp_path):
    plant, items = imported(tmp_path, AREAS)
    assert validate(plant) == []
    assert items["TK-100"]["subsystem"] == {"label": "SS-01 Feed", "colour": "green"}
    assert items["FT-101"]["subsystem"] == {"colour": "pink"}  # area found, no label read
    assert "subsystem" not in items["LIC-200"]  # outside both areas


def test_check_says_how_many_items_are_in_marked_subsystems(tmp_path):
    plant, items = imported(tmp_path, AREAS)
    n_in = sum("subsystem" in i for i in items.values())
    lines = [p for p in check_plant(plant) if p["rule"] == "subsystems"]
    assert len(lines) == 1 and lines[0]["severity"] == "info"
    assert lines[0]["message"].startswith(f"{n_in} items in 2 marked subsystems")


def test_plants_without_markups_are_unchanged(tmp_path):
    plant, items = imported(tmp_path)
    assert validate(plant) == []
    assert not any("subsystem" in i for i in items.values())
    assert not [p for p in check_plant(plant) if p["rule"] == "subsystems"]
