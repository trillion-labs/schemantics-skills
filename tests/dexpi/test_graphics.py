import copy
import re
from pathlib import Path

import pytest
from lxml import etree

from schemantics.dexpi.graphics.route import auto_route
from schemantics.dexpi.graphics.svg import render_svg
from schemantics.dexpi.graphics.symbols import place_symbol, symbol_for
from schemantics.dexpi.overlay import export_sheet
from schemantics.dexpi.project import project
from schemantics._vendor.pidkg.validate import validate_bytes

REF = Path(__file__).resolve().parents[1] / "fixtures" / "dexpi" / "reference_pid.xml"
NEW_UID = "01JF3KA0000000007Q2M9XK4BD"


@pytest.fixture(scope="module")
def ref():
    return REF.read_bytes()


@pytest.fixture(scope="module")
def sheet(ref):
    return project(ref, drawing_number="C01")


def edited(sheet, bbox=(0.5, 0.5, 0.52, 0.52)):
    s = copy.deepcopy(sheet)
    line = next(ln for ln in s["lines"] if len(ln["path"]) == 1 and ln["from"].get("item"))
    s["items"].append(
        {
            "uid": NEW_UID,
            "kind": "piping_component",
            "class": "BallValve",
            "tag": "V-120",
            "position": {"bbox": list(bbox)},
            "provenance": {"source": "moc-edit"},
        }
    )
    line["path"] = [NEW_UID, *line["path"]]
    return s


def test_reference_svg_has_every_object(ref, sheet):
    svg = render_svg(ref, sheet)
    root = etree.fromstring(svg.encode())
    uids = {g.get("data-uid") for g in root.iter("{http://www.w3.org/2000/svg}g") if g.get("data-uid")}
    for item in sheet["items"]:
        if item["class"] != "ProcessSignalGeneratingFunction":  # sensors are drawn inside their bubble
            assert item["uid"] in uids, item["tag"]
    assert {ln["uid"] for ln in sheet["lines"]} <= uids
    assert len(root.findall(".//{http://www.w3.org/2000/svg}text")) > 100


def test_svg_text_is_upright(ref, sheet):
    """DEXPI y points up; the title block text 'DEXPI' must render near the bottom of the sheet."""
    svg = render_svg(ref, sheet)
    w, h = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups())
    root = etree.fromstring(svg.encode())
    ys = [float(t.get("y")) for t in root.iter("{http://www.w3.org/2000/svg}text") if (t.text or "").strip() == "1"]
    assert ys and max(ys) > h * 0.9


def test_place_symbol_contain_fit():
    p = place_symbol("BallValve", [0.1, 0.1, 0.2, 0.15])
    cx, cy = 0.15, 0.125
    assert abs(p.cx - cx) < 0.005 and abs(p.cy - cy) < 0.005
    assert p.w <= 0.1 + 1e-9 and p.h <= 0.05 + 1e-9
    assert abs(p.w - 0.1) < 1e-6 or abs(p.h - 0.05) < 1e-6


def test_symbol_choice():
    assert symbol_for("BallValve", "piping_component").name == "BALL_VALVE"
    assert symbol_for("ProcessInstrumentationFunction", "instrument", "control-room").name == "INSTRUMENT_CONTROL_ROOM"
    assert symbol_for("SomethingNew", "equipment").name == "EQUIPMENT"


def test_auto_route_avoids_box():
    box = [0.4, 0.3, 0.6, 0.7]
    pts = auto_route((0.2, 0.5), (0.8, 0.5), [box])
    assert pts[0] == (0.2, 0.5) and pts[-1] == (0.8, 0.5)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        assert x0 == x1 or y0 == y1  # orthogonal
        for t in [i / 20 for i in range(21)]:
            x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            assert not (box[0] - 0.005 < x < box[2] + 0.005 and box[1] - 0.005 < y < box[3] + 0.005)
    assert len(pts) - 2 <= 4


def test_added_item_gets_shapeusage(ref, sheet):
    s = edited(sheet)
    out = export_sheet(s, ref).xml
    assert validate_bytes(out).ok
    root = etree.fromstring(out)
    group = next(
        g
        for g in root.iter("Object")
        if g.get("type") == "Core/Diagram.RepresentationGroup"
        and (g.find("References[@property='Represents']") is not None)
        and g.find("References[@property='Represents']").get("objects") == "#BallValve_7Q2M9XK4BD"
    )
    assert group.find(".//Object[@type='Core/Diagram.ShapeUsage']") is not None
    again = project(out, drawing_number="C01", existing=s)
    x0, y0, x1, y1 = next(i for i in again["items"] if i["uid"] == NEW_UID)["position"]["bbox"]
    assert abs((x0 + x1) / 2 - 0.51) < 0.005 and abs((y0 + y1) / 2 - 0.51) < 0.005


def test_added_item_drawn_in_svg(ref, sheet):
    s = edited(sheet)
    svg = render_svg(export_sheet(s, ref).xml, s)
    assert f'data-uid="{NEW_UID}"' in svg


def test_scan_sheet_exports_valid_dexpi():
    from tests.conftest import minimal_sheet

    out = export_sheet(minimal_sheet(), None).xml
    assert validate_bytes(out).ok
    again = project(out, drawing_number="PID-100")
    assert sorted(i["tag"] or "" for i in again["items"] if i["kind"] == "equipment") == ["TK-100"]
    assert len(again["lines"]) == 1 and len(again["lines"][0]["path"]) == 2


def test_new_items_marked(ref, sheet):
    s = edited(sheet)
    svg = render_svg(export_sheet(s, ref).xml, s)
    assert f'data-uid="{NEW_UID}" data-new="true"' in svg or re.search(f'data-uid="{NEW_UID}"[^>]*data-new="true"', svg)


def test_scan_sheet_with_inline_instrument_exports_valid_dexpi():
    import json

    from schemantics.importers.pidkg import from_pidkg

    fix = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
    sheet = from_pidkg(
        json.loads((fix / "kg/graph.json").read_text()),
        json.loads((fix / "extract/page_01.json").read_text()),
        drawing_rel="drawings/mini.pdf",
    )
    assert any(i["class"] == "InlineMeasuringElement" for i in sheet["items"])
    out = export_sheet(sheet, None).xml
    result = validate_bytes(out)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]


def test_svg_escapes_ids(sheet):
    s = copy.deepcopy(sheet)
    s["items"][0]["uid"] = 'x"><img src=x onerror=alert(1)>'
    s["items"][0]["provenance"] = {"source": "moc-edit"}
    svg = render_svg(None, s)
    assert "<img" not in svg
