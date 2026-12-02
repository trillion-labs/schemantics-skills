import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from schemantics.cli import main
from schemantics.importers.pidkg import ImportEmpty, from_pidkg
from schemantics.model.plant import Plant
from schemantics.model.validate import validate

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def graph():
    return json.loads((FIX / "kg/graph.json").read_text())


@pytest.fixture
def page1():
    return json.loads((FIX / "extract/page_01.json").read_text())


def as_plant(sheet):
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
    }
    return Plant(index=index, sheets={"units/u/a.plant.yaml": sheet})


def test_converter_output_validates(graph, page1):
    sheet = from_pidkg(graph, page1, drawing_rel="drawings/mini.pdf")
    assert validate(as_plant(sheet)) == []
    assert {i["tag"] for i in sheet["items"]} >= {"TK-100", "P-101", "FV-101", "LT-200", "FIC 101"}


def test_converter_keeps_only_drawn_signals(graph, page1):
    g = copy.deepcopy(graph)
    g["edges"].append({"id": "Ex", "source": "PI-102", "target": "FV-101", "type": "TRIPS", "derived": True})
    sheet = from_pidkg(g, page1, drawing_rel="drawings/mini.pdf")
    assert len(sheet["signals"]) == len(page1["signals"])
    tags = {i["uid"]: i["tag"] for i in sheet["items"]}
    assert ("PI-102", "FV-101") not in {(tags[s["from"]], tags.get(s["to"])) for s in sheet["signals"]}
    assert sheet["loops"] == []


def test_converter_keeps_bbox_and_route(graph, page1):
    p = copy.deepcopy(page1)
    p["lines"][0]["route"] = [[0.25, 0.6], [0.4, 0.6]]
    sheet = from_pidkg(graph, p, drawing_rel="drawings/mini.pdf")
    tank = next(i for i in sheet["items"] if i["tag"] == "TK-100")
    assert tank["position"]["bbox"] == [0.10, 0.30, 0.25, 0.60]
    assert sheet["lines"][0]["route"] == [[0.25, 0.6], [0.4, 0.6]]


def test_inline_instrument_becomes_inline_element(graph, page1):
    sheet = from_pidkg(graph, page1, drawing_rel="drawings/mini.pdf")
    ft = next(i for i in sheet["items"] if i["tag"] == "FT-101")
    assert ft["class"] == "InlineMeasuringElement" and ft["kind"] == "instrument"


def test_unreadable_sheet_raises(graph):
    with pytest.raises(ImportEmpty):
        from_pidkg(
            graph,
            {
                "page": 3,
                "sheet": {"drawing_number": "X"},
                "equipment": [],
                "components": [],
                "instruments": [],
                "lines": [],
            },
            drawing_rel="drawings/x.png",
        )


def test_cli_import_pidkg(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    drawing = tmp_path / "mini.pdf"
    drawing.write_bytes(b"%PDF-1.4 fake")
    assert main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    plant = Plant.load(root)
    assert len(plant.sheets) == 2 and validate(plant) == []
    assert (root / "drawings/mini.pdf").exists()
    tags = subprocess.run(["git", "tag"], cwd=root, capture_output=True, text=True).stdout.split()
    assert {"PID-100/rev-0", "PID-200/rev-0"} <= set(tags)


def test_cli_import_pidkg_empty_writes_nothing(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    (work / "extract").mkdir(parents=True)
    (work / "kg").mkdir()
    (work / "kg/graph.json").write_text(json.dumps({"nodes": [], "edges": []}))
    (work / "extract/page_01.json").write_text(
        json.dumps({"page": 1, "sheet": {"drawing_number": "X"}, "equipment": [], "components": [], "instruments": []})
    )
    before = (root / "plant.yaml").read_text()
    assert (
        main(["import-pidkg", str(work), "--unit", "u", "--drawing", str(work / "kg/graph.json"), "--root", str(root)])
        == 1
    )
    assert (root / "plant.yaml").read_text() == before
