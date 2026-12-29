"""The viewer's review tools: confirm, fix, mark areas and add missed items through POST /api/change."""

import json

import pytest

from schemantics_skills.model.plant import Plant
from schemantics_skills.serve import serve
from tests.conftest import U, minimal_sheet, write_plant
from tests.serve.test_server import req


@pytest.fixture
def plant(tmp_path):
    sheet = minimal_sheet("PID-100")
    for i in sheet["items"]:
        i["provenance"] = {"source": "claude-vision", "confidence": 0.8}
    return write_plant(tmp_path / "plant", {"units/u/a.plant.yaml": sheet})


@pytest.fixture
def server(plant):
    srv = serve(plant, agent_cmd=["true"], poll=0.1)
    yield srv
    srv.close()


def change(server, **body):
    r = req(server, "POST", "/api/change", body=body)
    return r.status, json.loads(r.read() or b"{}")


def sheet(plant):
    return next(iter(Plant.load(plant).sheets.values()))


def item(plant, uid):
    return next(i for i in sheet(plant)["items"] if i["uid"] == uid)


def sheet_uid(plant):
    return sheet(plant)["sheet"]["uid"]


def test_confirm_items_by_uid(server, plant):
    status, data = change(server, op="confirm", refs=[U(3)], by="J. Kim")
    assert status == 200 and "confirmed 1 item" in data["message"]
    p = item(plant, U(3))["provenance"]
    assert p["review"] == "confirmed" and p["reviewed_by"] == "J. Kim"


def test_fix_sets_the_tag_and_confirms(server, plant):
    status, _ = change(server, op="fix", ref=U(3), tag="XV-118", by="J. Kim")
    assert status == 200
    it = item(plant, U(3))
    assert it["tag"] == "XV-118" and it["provenance"]["review"] == "confirmed"


def test_mark_and_unmark_area_on_a_sheet_given_by_uid(server, plant):
    status, _ = change(
        server,
        op="mark-area",
        sheet=sheet_uid(plant),
        bbox=[0.1, 0.1, 0.3, 0.2],
        state="unreadable",
        by="J. Kim",
        note="torn",
    )
    assert status == 200
    [area] = sheet(plant)["review_areas"]
    assert area["state"] == "unreadable" and area["note"] == "torn" and area["bbox"] == [0.1, 0.1, 0.3, 0.2]
    assert change(server, op="unmark-area", uid=area["uid"])[0] == 200
    assert "review_areas" not in sheet(plant)


def test_add_missed_instrument_at_a_box(server, plant):
    status, _ = change(
        server, op="add-item", sheet=sheet_uid(plant), kind="instrument", cls="ProcessInstrumentationFunction", tag="PT-130",
        bbox=[0.5, 0.5, 0.52, 0.53],
    )  # fmt: skip
    assert status == 200
    new = next(i for i in sheet(plant)["items"] if i.get("tag") == "PT-130")
    assert new["position"]["bbox"] == [0.5, 0.5, 0.52, 0.53] and new["provenance"]["source"] == "manual"


def test_add_missed_valve_goes_on_its_line(server, plant):
    status, data = change(
        server, op="insert-in-line", line='4"-PW-001', cls="GateValve", tag="HV-9", bbox=[0.5, 0.5, 0.52, 0.53]
    )
    assert status == 200, data
    assert any(i.get("tag") == "HV-9" for i in sheet(plant)["items"])


@pytest.mark.parametrize(
    "body",
    [
        {"op": "confirm", "refs": [U(3)], "by": " "},  # no name
        {"op": "mark-area", "bbox": [0.5, 0.5, 0.4, 0.6], "state": "reviewed", "by": "J. Kim"},  # inverted box
        {"op": "fix", "ref": "NOPE-1", "tag": "X", "by": "J. Kim"},  # unknown item
        {"op": "delete-everything"},  # not an operation the viewer may run
    ],
)
def test_refusals_come_back_as_sentences_and_change_nothing(server, plant, body):
    before = (plant / "units/u/a.plant.yaml").read_text()
    status, data = change(server, **body)
    assert status == 409 and data["message"]
    assert (plant / "units/u/a.plant.yaml").read_text() == before


def test_change_needs_the_cookie(server):
    r = req(server, "POST", "/api/change", body={"op": "confirm", "refs": [U(3)], "by": "J. Kim"}, cookie=False)
    assert r.status == 403
