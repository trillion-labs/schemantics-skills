"""DXF export: an editable CAD drawing of a sheet, with what to check marked on it."""

import copy
import csv
import json
import shutil
from pathlib import Path

import ezdxf
import pytest
from PIL import Image

from schemantics.cli import main
from schemantics.dexpi.graphics.dxf import to_dxf
from schemantics.dexpi.overlay import export_sheet
from schemantics.importers.pidkg import from_pidkg
from schemantics.model.plant import Plant

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def page():
    return json.loads((FIX / "extract/page_01.json").read_text())


def _dxf(sheet, **kw):
    return to_dxf(sheet, export_sheet(sheet, None).xml, **kw)


def _texts(doc):
    return [
        (e.dxf.layer, e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text)
        for e in doc.modelspace().query("TEXT MTEXT")
    ]


def test_dxf_audits_clean(page):
    doc, _ = _dxf(from_pidkg(None, page, drawing_rel="drawings/mini.pdf"))
    assert len(doc.audit().errors) == 0
    assert doc.units == ezdxf.units.MM


def test_every_tag_is_editable_text_on_a_labels_layer(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    doc, _ = _dxf(sheet)
    texts = [t for layer, t in _texts(doc) if layer.endswith("LABELS")]
    flat = [" ".join(t.split()) for t in texts]
    for i in sheet["items"]:
        if i.get("tag"):
            letters_number = " ".join(i["tag"].replace("-", " ").split())
            assert i["tag"] in flat or letters_number in flat, i["tag"]


def test_layers_by_kind_and_nothing_on_layer_0(page):
    doc, _ = _dxf(from_pidkg(None, page, drawing_rel="drawings/mini.pdf"))
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"PIPING", "EQUIPMENT", "INSTRUMENTS", "LABELS"} <= layers
    assert "0" not in layers


def test_top_of_the_page_is_top_of_the_drawing(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    doc, _ = _dxf(sheet)
    ys = {
        t: e.dxf.insert.y
        for e in doc.modelspace().query("MTEXT TEXT")
        for t in [e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text]
    }
    # LIC-200 is near the top of the page (y 0.10), P-101 near the middle (y 0.55)
    lic = next(y for t, y in ys.items() if t.startswith("LIC"))
    assert lic > ys["P-101"]


def test_items_in_a_subsystem_go_on_its_layers(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    tk = next(i for i in sheet["items"] if i.get("tag") == "TK-100")
    tk["subsystem"] = {"label": "SS-01 Feed", "colour": "green"}
    doc, _ = _dxf(sheet)
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert "SS-01_FEED-EQUIPMENT" in layers
    assert doc.layers.get("SS-01_FEED-EQUIPMENT").color == 3  # green


def test_unsure_items_get_numbered_clouds_and_check_rows(page):
    p = copy.deepcopy(page)
    next(e for e in p["equipment"] if e["id"] == "P-101")["confidence"] = 0.5
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    doc, rows = _dxf(sheet)
    clouds = [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.layer == "CHECK-UNSURE"]
    assert len(clouds) == 1 and clouds[0].closed and any(b for *_, b in clouds[0].get_points("xyseb"))
    assert ("CHECK-UNSURE", "1") in _texts(doc)
    assert rows == [
        {
            "number": 1,
            "layer": "CHECK-UNSURE",
            "item": "P-101",
            "kind": "equipment",
            "grid": "D4",
            "why": "read with low confidence (0.50)",
            "note": "",
        }
    ]


def test_confirmed_items_are_not_marked_unsure(page):
    p = copy.deepcopy(page)
    next(e for e in p["equipment"] if e["id"] == "P-101")["confidence"] = 0.5
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    next(i for i in sheet["items"] if i.get("tag") == "P-101")["provenance"]["review"] = "confirmed"
    _, rows = _dxf(sheet)
    assert rows == []


def test_unreadable_areas_are_marked_not_redrawn(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    sheet["review_areas"] = [
        {
            "uid": "01JF3K00000000000000000AAA",
            "bbox": [0.8, 0.8, 0.95, 0.95],
            "state": "unreadable",
            "by": "a",
            "at": "2026-12-15",
            "note": "coffee stain",
        }
    ]
    doc, rows = _dxf(sheet)
    assert [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.layer == "CHECK-NOT-REDRAWN"]
    assert rows[-1]["layer"] == "CHECK-NOT-REDRAWN" and rows[-1]["note"] == "coffee stain"


def test_scan_goes_underneath_switched_off(page, tmp_path):
    png = tmp_path / "scan.png"
    Image.new("RGB", (420, 297), "white").save(png)
    doc, _ = _dxf(from_pidkg(None, page, drawing_rel="drawings/mini.pdf"), scan_image=png)
    images = doc.modelspace().query("IMAGE")
    assert len(images) == 1 and images[0].dxf.layer == "SCAN"
    assert doc.layers.get("SCAN").is_off()


def test_cli_writes_dxf_check_list_and_summary(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    drawing = tmp_path / "mini.pdf"
    drawing.write_bytes(b"%PDF-1.4 fake")
    assert main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    capsys.readouterr()
    out = tmp_path / "out" / "pid-100.dxf"
    assert main(["export", "PID-100", "-o", str(out), "--format", "dxf", "--root", str(root)]) == 0
    said = capsys.readouterr().out
    assert len(ezdxf.readfile(out).audit().errors) == 0
    header = next(csv.reader(out.with_suffix(".check.csv").open()))
    assert header == ["number", "layer", "item", "kind", "grid", "why", "note"]
    assert "PID-100:" in said and "to check" in said


def test_cli_puts_a_real_scan_underneath(tmp_path, capsys):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    drawing = tmp_path / "mini.pdf"
    Image.new("RGB", (1190, 842), "white").save(drawing, "PDF", resolution=72)
    assert main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    capsys.readouterr()
    out = tmp_path / "out" / "pid-100.dxf"
    assert main(["export", "PID-100", "-o", str(out), "--format", "dxf", "--root", str(root)]) == 0
    assert out.with_suffix(".scan.png").exists()
    (image,) = ezdxf.readfile(out).modelspace().query("IMAGE")
    assert image.image_def.dxf.filename == "pid-100.scan.png"
    assert "layer SCAN" in capsys.readouterr().out


def _files(*folders):
    return {p: p.read_bytes() for f in folders for p in sorted(f.rglob("*")) if p.is_file() and ".git" not in p.parts}


@pytest.mark.parametrize("beside", ["pid-100.dxf", "pid-100.check.csv", "pid-100.scan.png"])
@pytest.mark.parametrize("own", ["plant file", "plant.yaml", "source drawing"])
def test_no_file_of_the_export_may_replace_one_of_the_plants_own(tmp_path, capsys, beside, own):
    """A DXF export writes up to three files. If any one leads to a file of the plant, none is written."""
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    work = tmp_path / "work"
    shutil.copytree(FIX, work)
    drawing = tmp_path / "mini.pdf"
    Image.new("RGB", (1190, 842), "white").save(drawing, "PDF", resolution=72)
    assert main(["import-pidkg", str(work), "--unit", "feed", "--drawing", str(drawing), "--root", str(root)]) == 0
    sheet = next(iter(Plant.load(root).sheets.values()))["sheet"]
    target = {
        "plant file": next((root / "units").rglob("*.yaml")),
        "plant.yaml": root / "plant.yaml",
        "source drawing": root / sheet["source"]["file"],
    }[own]
    out = tmp_path / "out"
    out.mkdir()
    for name in ("pid-100.dxf", "pid-100.check.csv", "pid-100.scan.png"):
        (out / name).write_text("an earlier export")
    (out / beside).unlink()
    (out / beside).symlink_to(target)
    before = _files(root, out)
    capsys.readouterr()

    assert main(["export", "PID-100", "-o", str(out / "pid-100.dxf"), "--format", "dxf", "--root", str(root)]) == 1

    said = capsys.readouterr().out
    assert beside in said and "nothing was written" in said
    assert _files(root, out) == before
