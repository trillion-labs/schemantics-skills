"""Line ends written as {"item": id}, and valves drawn on no line (root valves, future stubs)."""

import copy
import json
from pathlib import Path

from schemantics_skills.importers.pidkg import from_pidkg
from schemantics_skills.model.check import check_plant
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


def _load():
    return json.loads((FIX / "kg/graph.json").read_text()), json.loads((FIX / "extract/page_01.json").read_text())


def as_plant(sheet):
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
    }
    return Plant(index=index, sheets={"units/u/a.plant.yaml": sheet})


def test_line_end_written_as_item_object_imports_like_a_plain_id():
    graph, page = _load()
    plain = from_pidkg(graph, page, drawing_rel="drawings/mini.pdf")
    as_obj = copy.deepcopy(page)
    as_obj["lines"][0]["from"] = {"item": page["lines"][0]["from"]}
    sheet = from_pidkg(graph, as_obj, drawing_rel="drawings/mini.pdf")
    tags = {i["uid"]: i.get("tag") for i in sheet["items"]}
    plain_tags = {i["uid"]: i.get("tag") for i in plain["items"]}
    assert tags[sheet["lines"][0]["from"]["item"]] == plain_tags[plain["lines"][0]["from"]["item"]] == "TK-100"
    assert validate(as_plant(sheet)) == []


def _with_loose_valve(name=None):
    graph, page = _load()
    page = copy.deepcopy(page)
    v = {"id": "V9", "kind": "gate_valve", "bbox": [0.1, 0.1, 0.12, 0.12]}
    if name:
        v["name"] = name
    page["components"].append(v)
    return from_pidkg(graph, page, drawing_rel="drawings/mini.pdf")


def test_valve_on_no_line_is_kept_and_only_warned_about():
    sheet = _with_loose_valve()
    assert not [i for i in validate(as_plant(sheet)) if "not on any line" in i.message]
    warn = [p for p in check_plant(as_plant(sheet)) if p["rule"] == "not_on_line"]
    assert len(warn) == 1 and warn[0]["severity"] == "warning"
    item = next(i for i in sheet["items"] if i["uid"] == warn[0]["uid"])
    assert warn[0]["message"] == f"{item['class']} is not on any line"


def test_not_on_line_message_never_shows_an_internal_id():
    sheet = _with_loose_valve(name='2" root valve')
    (warn,) = [p for p in check_plant(as_plant(sheet)) if p["rule"] == "not_on_line"]
    assert warn["message"].startswith('2" root valve')
    assert warn["uid"] not in warn["message"]
