"""Notes, set points, spec breaks, tables and the border are kept on the page and drawn in every export."""

import copy
import json
from pathlib import Path

import ezdxf  # noqa: F401
import pytest
from pydantic import ValidationError

from schemantics_skills.dexpi.graphics.dxf import to_dxf
from schemantics_skills.dexpi.graphics.svg import render_svg
from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.importers.pidkg import from_pidkg
from schemantics_skills.model.check import check_plant
from schemantics_skills.model.validate import _validator
from schemantics_skills.reader.models import PageExtraction
from tests.model.test_check import plant_of

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"

ANNOTATIONS = [
    {"id": "a1", "kind": "spec_break", "text": "A1A / B2B", "bbox": [0.36, 0.56, 0.40, 0.58], "confidence": 0.9},
    {"id": "a2", "kind": "tie_in", "text": "TI-07", "bbox": [0.08, 0.57, 0.12, 0.61], "confidence": 0.85},
    {
        "id": "a3",
        "kind": "set_point",
        "text": "H 80%",
        "bbox": [0.66, 0.53, 0.71, 0.55],
        "attached_to": "i1",
        "confidence": 0.8,
    },
    {
        "id": "a4",
        "kind": "note_ref",
        "text": "NOTE 3",
        "bbox": [0.45, 0.62, 0.50, 0.64],
        "rotation": 90,
        "confidence": 0.9,
    },
    {
        "id": "a5",
        "kind": "notes_block",
        "text": "1. ALL DIMENSIONS IN MM\n2. SLOPE TO DRAIN",
        "bbox": [0.70, 0.05, 0.95, 0.20],
        "confidence": 0.7,
    },
    {"id": "a6", "kind": "table", "text": "NOZZLE SCHEDULE", "bbox": [0.70, 0.22, 0.95, 0.35], "confidence": 0.7},
    {"id": "a7", "kind": "border", "bbox": [0.01, 0.01, 0.99, 0.99], "confidence": 1.0},
    {"id": "a8", "kind": "stamp", "text": "FOR CONSTRUCTION", "bbox": [0.05, 0.85, 0.20, 0.92], "confidence": 0.6},
    {"id": "a9", "kind": "other", "text": "HOLD", "bbox": [0.25, 0.30, 0.30, 0.33], "confidence": 0.5},
]


@pytest.fixture
def page():
    p = json.loads((FIX / "extract/page_01.json").read_text())
    instrument = next(e for e in p["instruments"] if e.get("tag") == "FT-101")
    anns = copy.deepcopy(ANNOTATIONS)
    anns[2]["attached_to"] = instrument["id"]
    return {**p, "annotations": anns}


def test_the_page_format_takes_annotations(page):
    PageExtraction.model_validate(page)
    bad = {**page, "annotations": [{**ANNOTATIONS[0], "kind": "doodle"}]}
    with pytest.raises(ValidationError):
        PageExtraction.model_validate(bad)


def test_import_keeps_each_kind_on_the_sheet(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    anns = sheet["annotations"]
    assert [a["kind"] for a in anns] == [a["kind"] for a in ANNOTATIONS]
    ft = next(i for i in sheet["items"] if i.get("tag") == "FT-101")
    sp = next(a for a in anns if a["kind"] == "set_point")
    assert sp["attached_to"] == ft["uid"] and sp["text"] == "H 80%"
    assert next(a for a in anns if a["kind"] == "note_ref")["rotation"] == 90
    assert all(a["uid"] and a["provenance"]["confidence"] for a in anns)
    assert not list(_validator("plant.v1.schema.json").iter_errors(sheet))  # fits the plant file


def test_a_page_without_annotations_is_unchanged(page):
    plain = {k: v for k, v in page.items() if k != "annotations"}
    assert "annotations" not in from_pidkg(None, plain, drawing_rel="drawings/mini.pdf")


def test_check_counts_them_and_warns_on_an_unknown_attachment(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    problems = check_plant(plant_of(sheet))
    info = [p for p in problems if p["rule"] == "annotations"]
    assert info and "9" in info[0]["message"]
    assert not [p for p in problems if p["rule"] == "annotation_target"]
    sheet["annotations"][2]["attached_to"] = "01JUNKNOWNUNKNOWNUNKNOWN00"
    warn = [p for p in check_plant(plant_of(sheet)) if p["rule"] == "annotation_target"]
    assert len(warn) == 1 and warn[0]["severity"] == "warning"


def test_svg_and_dxf_draw_them(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    xml = export_sheet(sheet, None).xml
    svg = render_svg(xml, sheet)
    for a in ANNOTATIONS:
        if a.get("text"):
            assert a["text"].split("\n")[0] in svg, a["kind"]
    doc, _ = to_dxf(sheet, xml)
    texts = [(e.dxf.layer, e.plain_text()) for e in doc.modelspace().query("MTEXT")]
    on_layer = " ".join(t for layer, t in texts if layer.endswith("ANNOTATIONS"))
    for a in ANNOTATIONS:
        if a.get("text"):
            assert a["text"].split("\n")[0] in on_layer, a["kind"]
    boxes = [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.layer.endswith("ANNOTATIONS")]
    assert len(boxes) >= 4  # notes block, table, border, stamp
    assert not [t for layer, t in texts if layer.endswith("LABELS") and t == "H 80%"]
