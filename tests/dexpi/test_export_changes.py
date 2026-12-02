"""Every change made with the change commands reaches the DEXPI export, or is reported as not expressible."""

from pathlib import Path

import pytest
from lxml import etree

from schemantics._vendor.pidkg.validate import validate_bytes
from schemantics.change import ops
from schemantics.cli import main
from schemantics.dexpi.overlay import export_sheet
from schemantics.model.plant import Plant

REF = Path(__file__).resolve().parents[1] / "fixtures" / "dexpi" / "reference_pid.xml"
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
