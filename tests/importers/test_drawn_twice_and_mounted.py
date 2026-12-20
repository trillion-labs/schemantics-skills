"""Model: one item drawn twice on a sheet; a valve mounted straight on equipment (no pipe drawn)."""

import copy
import json
from pathlib import Path

import pytest

from schemantics_draw._vendor.pidkg.validate import validate_bytes
from schemantics_draw.dexpi.overlay import export_sheet
from schemantics_skills.importers.pidkg import from_pidkg
from schemantics_draw.model.plant import Plant
from schemantics_draw.model.validate import validate
from schemantics_draw.oss_backend import check_draw_plant

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def page():
    return json.loads((FIX / "extract/page_01.json").read_text())


def as_plant(sheet):
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
    }
    return Plant(index=index, sheets={"units/u/a.plant.yaml": sheet})


def test_a_tag_drawn_twice_is_one_item_with_two_positions(page):
    p = copy.deepcopy(page)
    first = next(i for i in p["instruments"] if i.get("tag"))
    again = {**copy.deepcopy(first), "id": "DISPLAY", "location": "dcs", "bbox": [0.80, 0.10, 0.84, 0.14]}
    p["instruments"].append(again)
    p["signals"].append({"from": "DISPLAY", "to": first["id"], "type": "software", "purpose": "measurement"})
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    same = [i for i in sheet["items"] if i.get("tag") == first["tag"]]
    assert len(same) == 1
    assert same[0]["also_at"] == [{"bbox": [0.8, 0.1, 0.84, 0.14], "note": "dcs"}]
    assert validate(as_plant(sheet)) == []
    assert not any(pr["rule"] == "OBJECT_TAG_DUPLICATE" for pr in check_draw_plant(as_plant(sheet)))
    assert all(s["from"] != s["to"] for s in sheet["signals"])  # a signal between the two copies is dropped


def test_a_valve_mounted_on_a_tank_is_a_direct_connection(page):
    p = copy.deepcopy(page)
    tank = next(e for e in p["equipment"] if e.get("tag") == "TK-100")
    p["components"].append(
        {
            "id": "DRAIN",
            "tag": "V-900",
            "kind": "ball_valve",
            "mounted_on": tank["id"],
            "bbox": [0.12, 0.62, 0.14, 0.64],
        }
    )
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    valve = next(i for i in sheet["items"] if i.get("tag") == "V-900")
    tank_uid = next(i["uid"] for i in sheet["items"] if i.get("tag") == "TK-100")
    direct = [ln for ln in sheet["lines"] if ln.get("connection") == "direct"]
    assert len(direct) == 1 and direct[0]["from"]["item"] == tank_uid and direct[0]["to"] == {"item": valve["uid"]}
    assert validate(as_plant(sheet)) == []


def test_both_export_as_valid_dexpi(page):
    p = copy.deepcopy(page)
    tank = next(e for e in p["equipment"] if e.get("tag") == "TK-100")
    p["components"].append(
        {
            "id": "DRAIN",
            "tag": "V-900",
            "kind": "ball_valve",
            "mounted_on": tank["id"],
            "bbox": [0.12, 0.62, 0.14, 0.64],
        }
    )
    first = next(i for i in p["instruments"] if i.get("tag"))
    p["instruments"].append(
        {**copy.deepcopy(first), "id": "DISPLAY", "location": "dcs", "bbox": [0.8, 0.1, 0.84, 0.14]}
    )
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    result = export_sheet(sheet, None)
    check = validate_bytes(result.xml)
    assert check.ok, [*check.xsd_errors, *check.model_errors][:3]
    assert b"Plant/Piping.DirectPipingConnection" in result.xml
    from schemantics_draw.dexpi.graphics.fresh import _ident
    from schemantics_draw.dexpi.ids import mint_dexpi_id

    inst = next(i for i in sheet["items"] if i.get("tag") == first["tag"])
    dexpi_id = _ident(mint_dexpi_id(inst["class"], inst["uid"]))
    assert result.xml.count(f'objects="#{dexpi_id}" property="Represents"'.encode()) >= 2


def test_direct_connection_survives_a_round_trip(page):
    from schemantics_draw.dexpi.project import project

    p = copy.deepcopy(page)
    tank = next(e for e in p["equipment"] if e.get("tag") == "TK-100")
    p["components"].append(
        {
            "id": "DRAIN",
            "tag": "V-900",
            "kind": "ball_valve",
            "mounted_on": tank["id"],
            "bbox": [0.12, 0.62, 0.14, 0.64],
        }
    )
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    back = project(export_sheet(sheet, None).xml, drawing_number="PID-100")
    tags = {i["uid"]: i.get("tag") for i in back["items"]}
    direct = [ln for ln in back["lines"] if ln.get("connection") == "direct"]
    assert len(direct) == 1
    assert tags.get(direct[0]["from"].get("item")) == "TK-100"
    assert tags.get(direct[0]["to"].get("item")) == "V-900"
