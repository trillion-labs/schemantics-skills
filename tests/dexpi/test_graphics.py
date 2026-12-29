import copy
import re
from pathlib import Path

import pytest
from lxml import etree

from schemantics_skills.dexpi.graphics.route import auto_route
from schemantics_skills.dexpi.graphics.svg import render_svg
from schemantics_skills.dexpi.graphics.symbols import place_symbol, symbol_for
from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.dexpi.project import project
from schemantics_skills._vendor.pidkg.validate import validate_bytes

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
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


def test_svg_is_not_flipped(ref, sheet):
    """DEXPI 2.0 y points down: as in the spec's own rendering of the reference P&ID, the title block and the
    equipment data tables sit at the bottom of the sheet, and each table label sits inside its row."""
    svg = render_svg(ref, sheet)
    w, h = (float(v) for v in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups())
    root = etree.fromstring(svg.encode())
    texts = {}
    for t in root.iter("{http://www.w3.org/2000/svg}text"):
        texts.setdefault((t.text or "").strip(), t)  # first one drawn: the leftmost table
    assert float(texts["DEXPI example PID"].get("y")) > h * 0.8
    label = texts["Design Speed / Design Power max. Diam. Wheel"]
    assert float(label.get("y")) > h * 0.8 and float(label.get("x")) < w * 0.2
    assert label.get("text-anchor") == "start" and label.get("dominant-baseline") == "auto"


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

    from schemantics_skills.importers.pidkg import from_pidkg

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


def _mini_scan_sheet():
    import json

    from schemantics_skills.importers.pidkg import from_pidkg

    fix = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
    return from_pidkg(
        json.loads((fix / "kg/graph.json").read_text()),
        json.loads((fix / "extract/page_01.json").read_text()),
        drawing_rel="drawings/mini.pdf",
    )


def test_scan_sheet_with_unclassified_items_exports_valid_dexpi():
    """Items read from a scan whose kind pid-to-kg could not name are Unclassified*: not DEXPI classes."""
    s = _mini_scan_sheet()
    tank = next(i for i in s["items"] if i["tag"] == "TK-100")
    tank["class"] = "UnclassifiedEquipment"
    valve = next(i for i in s["items"] if i["kind"] == "piping_component")
    valve["class"] = "UnclassifiedPipingComponent"
    out = export_sheet(s, None).xml
    result = validate_bytes(out)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]
    again = project(out, drawing_number="X")
    assert {"UnclassifiedEquipment", "UnclassifiedPipingComponent"} <= {i["class"] for i in again["items"]}


def test_scan_sheet_with_bare_pipe_exports_valid_dexpi():
    """A pipe with nothing drawn on it, between two pieces of equipment, has no segment items."""
    s = _mini_scan_sheet()
    tank = next(i for i in s["items"] if i["tag"] == "TK-100")
    pump = next(i for i in s["items"] if i["tag"] == "P-101")
    s["lines"].append(
        {
            "uid": NEW_UID,
            "from": {"item": pump["uid"]},
            "to": {"item": tank["uid"]},
            "path": [],
            "flow_direction": "shown",
            "provenance": {"source": "claude-vision"},
        }
    )
    result = validate_bytes(export_sheet(s, None).xml)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]


def test_scan_sheet_untagged_instrument_exports_its_letters():
    s = _mini_scan_sheet()
    lt = next(i for i in s["items"] if i["tag"] == "LT-200")
    lt["tag"], lt["name"] = None, "LG"
    out = export_sheet(s, None).xml
    assert validate_bytes(out).ok
    again = project(out, drawing_number="X")
    assert "LG" in {i["tag"] for i in again["items"] if i["kind"] == "instrument"}


def test_scan_sheet_with_safety_valve_exports_valid_dexpi():
    """SafetyValveOrFitting has no PipingComponentNumber; its number is a PositionNumber."""
    s = _mini_scan_sheet()
    valve = next(i for i in s["items"] if i["kind"] == "piping_component" and i.get("tag"))
    valve["class"] = "SafetyValveOrFitting"
    out = export_sheet(s, None).xml
    result = validate_bytes(out)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]
    again = project(out, drawing_number="X")
    assert valve["tag"] in {i["tag"] for i in again["items"]}


def test_scan_sheet_pipe_from_open_end_to_off_page_connector_exports_valid_dexpi():
    """A pipe cut by the sheet edge that leaves through a flag has only its downstream end."""
    s = _mini_scan_sheet()
    conn = {"uid": "01JF3KA0000000007Q2M9XK4BF", "direction": "out", "name": "", "other_sheet": "PID-900"}
    s["connectors"].append(conn)
    s["boundaries"].append({"uid": "01JF3KA0000000007Q2M9XK4BE", "name": "sheet edge", "direction": "source"})
    s["lines"].append(
        {
            "uid": NEW_UID,
            "from": {"boundary": "01JF3KA0000000007Q2M9XK4BE"},
            "to": {"connector": conn["uid"]},
            "path": [],
            "flow_direction": "shown",
            "provenance": {"source": "claude-vision"},
        }
    )
    result = validate_bytes(export_sheet(s, None).xml)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]


def test_inserted_safety_valve_exports_valid_dexpi(ref, sheet):
    s = edited(sheet)
    next(i for i in s["items"] if i["uid"] == NEW_UID)["class"] = "SafetyValveOrFitting"
    out = export_sheet(s, ref).xml
    result = validate_bytes(out)
    assert result.ok, [*result.xsd_errors, *result.model_errors][:3]
    assert "V-120" in {i["tag"] for i in project(out, drawing_number="C01")["items"]}
