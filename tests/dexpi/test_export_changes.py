"""Every change made with the change commands reaches the DEXPI export, or is reported as not expressible."""

from pathlib import Path

import pytest
from lxml import etree

from schemantics_skills._vendor.pidkg.validate import validate_bytes
from schemantics_skills.change import ops
from schemantics_skills.cli import main
from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.model.plant import Plant

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
REL = "units/area-47/123-a93.plant.yaml"


@pytest.fixture
def plant(tmp_path):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    return root


def export(root):
    sheet = Plant.load(root).sheets[REL]
    result = export_sheet(sheet, (root / sheet["sheet"]["source"]["file"]).read_bytes())
    check = validate_bytes(result.xml)
    assert check.ok, [*check.xsd_errors, *check.model_errors][:3]
    return etree.fromstring(result.xml), result.report


def obj_for(root, xml, tag):
    p = Plant.load(root)
    o = p.by_uid()[p.resolve(tag)][2]
    return next(e for e in xml.iter("Object") if e.get("id") == o["dexpi_id"])


def text(obj, prop):
    return [t.text for t in obj.find(f"Data[@property='{prop}']").iter("String")]


def test_equipment_name_is_exported(plant):
    ops.set_attribute(plant, ref="T4750", key="name", value="Feed tank")
    xml, report = export(plant)
    assert "Feed tank" in text(obj_for(plant, xml, "T4750"), "EquipmentDescription")
    assert report == []


def test_valve_name_is_exported(plant):
    ops.set_attribute(plant, ref="HV4750.01", key="name", value="Tank inlet isolation")
    xml, report = export(plant)
    assert text(obj_for(plant, xml, "HV4750.01"), "PipingComponentName") == ["Tank inlet isolation"]
    assert report == []


def test_instrument_retag_and_location_are_exported(plant):
    ops.set_attribute(plant, ref="PI4712.01", key="tag", value="PI-4712.09")
    ops.set_attribute(plant, ref="PI-4712.09", key="location", value="control-room")
    xml, report = export(plant)
    pif = obj_for(plant, xml, "PI-4712.09")
    assert text(pif, "ProcessInstrumentationFunctionNumber") == ["4712.09"]
    loc = pif.find("Data[@property='Location']/DataReference").get("data")
    assert loc == "Plant/Enumerations.LocationClassification.CentralLocation"
    assert report == []


def test_line_data_is_exported(plant):
    for key, value in (("size", "DN100"), ("service", "CW"), ("spec", "B2")):
        ops.set_attribute(plant, ref="47123", key=key, value=value)
    ops.set_attribute(plant, ref="47123", key="line_number", value="47123A")
    xml, report = export(plant)
    seg = obj_for(plant, xml, "47123A")
    system = seg.getparent().getparent()
    assert text(seg, "NominalDiameterRepresentation") == ["DN100"]
    assert text(seg, "FluidCode") == ["CW"] and text(seg, "PipingClassCode") == ["B2"]
    assert text(system, "LineNumber") == ["47123A"]
    assert report == []


def test_valve_positions_are_reported_as_not_expressible(plant):
    ops.set_attribute(plant, ref="HV4750.01", key="fail_position", value="FC")
    _, report = export(plant)
    assert any("HV4750.01" in r and "fail_position" in r and "DEXPI 2.0.1" in r for r in report)


def test_scan_sheet_local_panel_instrument_exports_valid():
    from tests.conftest import minimal_sheet

    s = minimal_sheet()
    for i in s["items"]:
        if i["kind"] == "instrument":
            i["location"] = "local-panel"
    assert any(i["kind"] == "instrument" for i in s["items"])
    out = export_sheet(s, None).xml
    assert validate_bytes(out).ok
    assert b"LocationClassification.ControlPanel" in out


def reproject(root, xml_bytes):
    from schemantics_skills.dexpi.project import project

    sheet = Plant.load(root).sheets[REL]
    return project(xml_bytes, drawing_number="123/A93", existing=sheet)


def signal_pairs(sheet):
    from schemantics_skills.model.plant import tag_key

    tag = {i["uid"]: tag_key(i.get("tag") or "") for i in sheet["items"]}
    return {(tag.get(s["from"]), tag.get(s["to"])) for s in sheet["signals"]}


def pair(a, b):
    from schemantics_skills.model.plant import tag_key

    return (tag_key(a), tag_key(b))


def export_bytes(root):
    sheet = Plant.load(root).sheets[REL]
    r = export_sheet(sheet, (root / sheet["sheet"]["source"]["file"]).read_bytes())
    check = validate_bytes(r.xml)
    assert check.ok, [*check.xsd_errors, *check.model_errors][:3]
    return r.xml, r.report


def test_signal_to_an_actuated_valve(plant):
    ops.add_signal(plant, frm="PI4712.01", to="PV4712.02", type="electrical", purpose="control")
    out, report = export_bytes(plant)
    assert pair("PI4712.01", "PV4712.02") in signal_pairs(reproject(plant, out))
    assert report == []


def test_trip_to_a_plain_valve_creates_its_actuating_system(plant):
    ops.add_signal(plant, frm="TICSA4750.03", to="C10", type="electrical", purpose="trip")
    out, report = export_bytes(plant)
    assert pair("TICSA4750.03", "C10") in signal_pairs(reproject(plant, out))
    assert any("trip" in r and "DEXPI 2.0.1" in r for r in report)  # purpose has no DEXPI property
    xml = etree.fromstring(out)
    lines = [
        g
        for g in xml.iter("Object")
        if g.get("type") == "Core/Diagram.RepresentationGroup"
        and (g.find("References[@property='Represents']").get("objects") or "").startswith("#SignalConveyingFunction_")
    ]
    assert lines and lines[0].find(".//Object[@type='Core/Diagram.ConnectorLine']") is not None


def test_signal_between_two_instruments(plant):
    ops.add_signal(plant, frm="PI4712.01", to="TICSA4750.03", type="software", purpose="alarm")
    out, _ = export_bytes(plant)
    assert pair("PI4712.01", "TICSA4750.03") in signal_pairs(reproject(plant, out))


def test_removed_signal_leaves_the_file(plant):
    p = Plant.load(plant)
    sheet = p.sheets[REL]
    before = signal_pairs(sheet)
    gone = next(s for s in sheet["signals"] if s["purpose"] == "control")
    ops.remove(plant, ref=gone["uid"])
    out, _ = export_bytes(plant)
    tags = {i["uid"]: i.get("tag") or "" for i in sheet["items"]}
    assert signal_pairs(reproject(plant, out)) == before - {pair(tags[gone["from"]], tags[gone["to"]])}
    assert gone["dexpi_id"].encode() not in out


def test_scanned_sheet_exports_its_signals():
    import json

    from schemantics_skills.dexpi.project import project
    from schemantics_skills.importers.pidkg import from_pidkg

    fix = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
    sheet = from_pidkg(
        json.loads((fix / "kg/graph.json").read_text()),
        json.loads((fix / "extract/page_01.json").read_text()),
        drawing_rel="drawings/mini.pdf",
    )
    result = export_sheet(sheet, None)
    check = validate_bytes(result.xml)
    assert check.ok, [*check.xsd_errors, *check.model_errors][:3]
    back = project(result.xml, drawing_number="PID-100")
    assert len(back["signals"]) >= 1
    assert not any("signal line(s)" in r for r in result.report)


def test_new_instrument_shows_its_tag_in_the_bubble(plant):
    """A new instrument is drawn with its letters above and its number below the centre of the bubble, like the
    instruments already on the sheet, both in the exported file and in the viewer."""
    import re

    from schemantics_skills.dexpi.graphics.svg import render_svg
    from schemantics_skills.dexpi.ids import mint_dexpi_id

    ops.add_item(
        plant, cls="ProcessInstrumentationFunction", kind="instrument", tag="PI-120", near="T4750", location="field"
    )
    xml, report = export(plant)
    p = Plant.load(plant)
    uid = p.resolve("PI-120")
    did = mint_dexpi_id("ProcessInstrumentationFunction", uid)
    group = next(
        g
        for g in xml.iter("Object")
        if g.get("type") == "Core/Diagram.RepresentationGroup"
        and g.find(f"References[@property='Represents'][@objects='#{did}']") is not None
    )
    texts = [t for t in group.iter("Object") if t.get("type") == "Core/Diagram.Text"]
    assert [t.find("Data[@property='Text']/String").text for t in texts] == ["PI", "120"]
    letters_y, number_y = (float(t.find("Data[@property='Position']//Data[@property='Y']/Double").text) for t in texts)
    assert letters_y < number_y  # letters on top, as on the sheet (DEXPI y points down)
    fragments = [
        a.find("Data[@property='AttributeName']/String").text
        for a in group.iter("Object")
        if a.get("type") == "Core/Diagram.AttributeRepresentation"
    ]
    assert fragments == [
        "ProcessInstrumentationFunctionCategory",
        "ProcessInstrumentationFunctions",
        "ProcessInstrumentationFunctionNumber",
    ]

    svg = render_svg(etree.tostring(xml), p.sheets[REL])
    drawn = re.search(rf'<g data-uid="{uid}"[^>]*>(.*?)</g>', svg).group(1)
    assert re.findall(r"<text[^>]*>([^<]*)</text>", drawn) == ["PI", "120"]
