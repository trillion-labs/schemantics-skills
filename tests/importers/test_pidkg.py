import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.importers.pidkg import ImportEmpty, from_pidkg
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate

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


def test_tag_drawn_on_two_sheets_imports(tmp_path, capsys):
    """Review I2: pump P-101 drawn on both pages must not give one id to two sheets."""
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    p1 = json.loads((work / "extract/page_01.json").read_text())
    p2_path = work / "extract/page_02.json"
    p2 = json.loads(p2_path.read_text())
    pump = copy.deepcopy(next(e for e in p1["equipment"] if e.get("tag") == "P-101"))
    pump["id"] = "P2PUMP"
    p2["equipment"].append(pump)
    p2_path.write_text(json.dumps(p2))
    drawing = tmp_path / "mini.pdf"
    drawing.write_bytes(b"%PDF-1.4 fake")
    assert main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    plant = Plant.load(root)
    assert validate(plant) == []
    pumps = [i for s in plant.sheets.values() for i in s["items"] if i.get("tag") == "P-101"]
    assert len(pumps) == 2 and pumps[0]["uid"] != pumps[1]["uid"]


def test_line_to_item_on_other_sheet_ends_at_a_named_boundary(graph):
    p2 = json.loads((FIX / "extract/page_02.json").read_text())
    sheet = from_pidkg(graph, p2, drawing_rel="drawings/mini.pdf")
    line = next(ln for ln in sheet["lines"] if ln.get("line_number") == '4"-PW-001')
    b = next(b for b in sheet["boundaries"] if b["uid"] == line["to"]["boundary"])
    assert "TK-100" in b["name"] and b["direction"] == "sink"


def _import(tmp_path, work, drawing_name="mini.pdf"):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    drawing = tmp_path / drawing_name
    drawing.write_bytes(b"%PDF-1.4 fake")
    code = main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)])
    return code, root


def test_routes_from_sidecar_file(tmp_path, capsys):
    """pid-to-kg's schema rejects extra fields on lines, so routes are kept beside the page file."""
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    (work / "routes").mkdir()
    (work / "routes/page_01.json").write_text(json.dumps({"routes": {"L1": [[0.25, 0.6], [0.4, 0.6]]}}))
    code, root = _import(tmp_path, work)
    assert code == 0
    sheet = next(s for s in Plant.load(root).sheets.values() if s["sheet"]["drawing_number"] == "PID-100")
    assert [[0.25, 0.6], [0.4, 0.6]] in [ln.get("route") for ln in sheet["lines"]]


def test_untitled_sheets_are_numbered_after_the_drawing_file(tmp_path, capsys):
    """A crop or scan without a title block must not become SHEET-1 in every import."""
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    for f in (work / "extract").glob("page_*.json"):
        p = json.loads(f.read_text())
        p["sheet"].pop("drawing_number")
        f.write_text(json.dumps(p))
    code, root = _import(tmp_path, work, "AB-12.pdf")
    assert code == 0
    assert {s["sheet"]["drawing_number"] for s in Plant.load(root).sheets.values()} == {"AB-12-1", "AB-12-2"}


def test_single_untitled_sheet_takes_the_file_name(graph, page1):
    p = copy.deepcopy(page1)
    p["sheet"].pop("drawing_number")
    sheet = from_pidkg(graph, p, drawing_rel="drawings/V01_03_028.png", default_number="V01_03_028")
    assert sheet["sheet"]["drawing_number"] == "V01_03_028"


def test_same_tag_drawn_twice_on_a_sheet_imports(graph, page1):
    """A field transmitter and its shared display in the control system are often both drawn as PT-012."""
    p = copy.deepcopy(page1)
    twin = copy.deepcopy(next(i for i in p["instruments"] if i["tag"] == "LT-200"))
    twin.update(id="LT-200.DCS", location="dcs")
    p["instruments"].append(twin)
    sheet = from_pidkg(graph, p, drawing_rel="drawings/mini.pdf")
    assert validate(as_plant(sheet)) == []
    lts = [i for i in sheet["items"] if i.get("tag") == "LT-200"]
    assert len(lts) == 1  # one instrument, drawn twice
    assert lts[0]["also_at"] == [{"bbox": lts[0]["also_at"][0]["bbox"], "note": "dcs"}]


def test_untagged_instruments_are_not_tagged_with_their_letters(graph, page1):
    p = copy.deepcopy(page1)
    for n in (1, 2):
        p["instruments"].append({"id": f"LG{n}", "function": "LG", "location": "field", "bbox": [0.1, 0.1, 0.12, 0.12]})
    sheet = from_pidkg(graph, p, drawing_rel="drawings/mini.pdf")
    assert validate(as_plant(sheet)) == []
    lgs = [i for i in sheet["items"] if i.get("name") == "LG"]
    assert len(lgs) == 2 and all(i["tag"] is None for i in lgs)


def test_abstract_dexpi_class_falls_back_to_unclassified(graph, page1):
    """pid-to-kg writes the abstract base PipingComponent for a kind it can't name; DEXPI can't hold abstract
    classes, so such items come in as Unclassified*."""
    g = copy.deepcopy(graph)
    for n in g["nodes"]:
        if any(p.get("local_id") == "V1" for p in n.get("provenance") or []):
            n["dexpi_class"] = "PipingComponent"
    sheet = from_pidkg(g, page1, drawing_rel="drawings/mini.pdf")
    v1 = next(
        i
        for i in sheet["items"]
        if i["kind"] == "piping_component" and i["class"] in ("UnclassifiedPipingComponent", "PipingComponent")
    )
    assert v1["class"] == "UnclassifiedPipingComponent"


def test_two_gauges_with_one_tag_stay_two_items(graph, page1):
    """Duplex pumps: both discharge gauges are printed PI-0502 in the field. They are two instruments, not one."""
    p = copy.deepcopy(page1)
    for n, box in ((1, [0.1, 0.1, 0.12, 0.12]), (2, [0.3, 0.1, 0.32, 0.12])):
        p["instruments"].append({"id": f"PI{n}", "tag": "PI-0502", "function": "PI", "location": "field", "bbox": box})
    sheet = from_pidkg(graph, p, drawing_rel="drawings/mini.pdf")
    assert validate(as_plant(sheet)) == []
    gauges = [i for i in sheet["items"] if i.get("tag") == "PI-0502" or "PI-0502" in (i.get("name") or "")]
    assert len(gauges) == 2 and not any(g.get("also_at") for g in gauges)
