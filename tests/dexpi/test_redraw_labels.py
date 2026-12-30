"""A drawing read from a scan carries its text: tags, line numbers, valve sizes and off-page connectors, written into
the DEXPI graphics so every tool that opens the file shows them (and the SVG and DXF draw them once, from there)."""

import copy
import json
from pathlib import Path

import pytest
from lxml import etree

from schemantics.dexpi.geometry import read_sheet
from schemantics.dexpi.graphics.fresh import fresh_object_ids
from schemantics.dexpi.graphics.svg import render_svg
from schemantics.dexpi.overlay import export_sheet
from schemantics.importers.pidkg import from_pidkg

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def page():
    return json.loads((FIX / "extract/page_01.json").read_text())


def _texts(sheet):
    """(text, owner uid, primitive) for every text drawn in the DEXPI export."""
    xml = export_sheet(sheet, None).xml
    geo = read_sheet(etree.fromstring(xml))
    owners = fresh_object_ids(sheet)
    return [(p.text, owners.get(p.owner), p) for p in geo.primitives if p.kind == "text"], geo, owners


def test_every_tag_is_text_in_the_dexpi_file(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    texts, _, _ = _texts(sheet)
    by_owner: dict[str, list[str]] = {}
    for t, uid, _ in texts:
        by_owner.setdefault(uid, []).append(t)
    for i in sheet["items"]:
        if i.get("tag"):
            shown = " ".join(by_owner.get(i["uid"], []))
            assert all(part in shown for part in i["tag"].replace("-", " ").split()), i["tag"]


def test_svg_draws_each_tag_once(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    svg = render_svg(export_sheet(sheet, None).xml, sheet)
    assert svg.count(">TK-100<") == 1
    assert svg.count(">LIC<") == 1


def test_line_numbers_are_drawn_on_their_pipes(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    texts, _, _ = _texts(sheet)
    for ln in sheet["lines"]:
        assert (ln["line_number"], ln["uid"]) in {(t, uid) for t, uid, _ in texts}, ln["line_number"]


def test_untagged_valve_with_a_size_gets_a_label(page):
    p = copy.deepcopy(page)
    next(c for c in p["components"] if c["id"] == "V1")["size"] = '2"'
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    texts, _, _ = _texts(sheet)
    v1 = next(i for i in sheet["items"] if i["kind"] == "piping_component" and i.get("size") == '2"')
    assert ('2"', v1["uid"]) in {(t, uid) for t, uid, _ in texts}
    v2 = next(i for i in sheet["items"] if i["class"] == "CheckValve")
    assert not [t for t, uid, _ in texts if uid == v2["uid"]]


def test_off_page_connector_is_a_box_with_the_other_sheet(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    texts, geo, owners = _texts(sheet)
    line = next(ln for ln in sheet["lines"] if "connector" in ln["to"])
    assert any("PID-200" in t and uid == line["uid"] for t, uid, _ in texts)
    boxes = [p for p in geo.primitives if p.kind == "polyline" and p.closed and owners.get(p.owner) == line["uid"]]
    assert boxes


def test_a_line_that_comes_from_one_sheet_and_goes_to_another_shows_both(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    line = next(ln for ln in sheet["lines"] if "connector" in ln["to"])
    outlet = next(c for c in sheet["connectors"] if c["uid"] == line["to"]["connector"])
    inlet = copy.deepcopy(outlet)
    inlet |= {"uid": "01MB0000000000000000INLET0", "other_sheet": "PID-099", "name": "Feed from storage"}
    inlet["position"]["bbox"] = [0.02, 0.45, 0.08, 0.48]
    inlet.pop("dexpi_id", None)
    sheet["connectors"].append(inlet)
    line["from"] = {"connector": inlet["uid"]}

    texts, geo, owners = _texts(sheet)
    of_line = [t for t, uid, _ in texts if uid == line["uid"]]
    for text in ("PID-099", "Feed from storage", outlet["other_sheet"]):
        assert of_line.count(text) == 1, text
    boxes = [p for p in geo.primitives if p.kind == "polyline" and p.closed and owners.get(p.owner) == line["uid"]]
    x0, _, x1, _ = inlet["position"]["bbox"]
    left = [b for b in boxes if x0 - 0.01 <= geo.normalize(*b.points[0])[0] <= x1 + 0.01]
    assert len(boxes) == 2 and len(left) == 1  # one at each end


def test_labels_on_a_dense_row_do_not_overlap(page):
    p = copy.deepcopy(page)
    for k in range(6):
        x = 0.30 + k * 0.025
        p["equipment"].append({"id": f"E{k}", "tag": f"V-90{k}", "class": "Vessel", "bbox": [x, 0.8, x + 0.02, 0.84]})
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    texts, _, _ = _texts(sheet)
    boxes = []
    for t, _, prim in texts:
        if t.startswith("V-90"):
            (x, y), w, h = prim.points[0], len(t) * prim.size * 0.6, prim.size
            boxes.append(
                (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
                if not prim.rotation
                else (x - h / 2, y - w / 2, x + h / 2, y + w / 2)
            )
    assert len(boxes) == 6
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]), (a, b)
