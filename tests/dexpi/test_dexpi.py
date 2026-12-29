from collections import Counter
from pathlib import Path

import pytest
from lxml import etree

from schemantics_skills.dexpi.ids import mint_dexpi_id
from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.dexpi.project import WrongDexpiVersion, project
from schemantics_skills.model.diff import diff_plants
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from schemantics_skills._vendor.pidkg.validate import validate_bytes

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
REL = "units/u/c01.plant.yaml"


@pytest.fixture(scope="module")
def ref() -> bytes:
    return REF.read_bytes()


@pytest.fixture(scope="module")
def sheet(ref) -> dict:
    return project(ref, drawing_number="C01")


def as_plant(*sheets: dict) -> Plant:
    names = [f"units/u/s{i}.plant.yaml" for i in range(len(sheets))]
    index = {
        "schema_version": 1,
        "plant": {"uid": "01JF3K00000000000000009999", "name": "t"},
        "units": [{"id": "u", "name": "u", "sheets": names}],
    }
    return Plant(index=index, sheets=dict(zip(names, sheets)))


def c14n_objects(xml: bytes) -> Counter:
    root = etree.fromstring(xml)
    return Counter(etree.tostring(o, method="c14n") for o in root.iter("Object"))


def test_vendored_validator_accepts_reference(ref):
    assert validate_bytes(ref).ok is True


def test_projection_counts(sheet):
    items = sheet["items"]
    eq = sorted(i["class"] for i in items if i["kind"] == "equipment")
    assert eq == sorted(["Tank", "CentrifugalPump", "ReciprocatingPump", "TubularHeatExchanger", "PlateHeatExchanger"])
    assert sum(i["kind"] == "piping_component" for i in items) == 19
    assert sum(i["kind"] == "instrument" for i in items) == 7
    assert len(sheet["connectors"]) == 2
    assert len(sheet["lines"]) == 23
    assert len(sheet["loops"]) == 4
    assert len(sheet["signals"]) == 6


def test_projection_tags(sheet):
    tags = {i["tag"] for i in sheet["items"] if i["kind"] == "instrument"}
    assert {"PI-4712.01", "PICSA-4712.02", "HS-4750.01", "TICSA-4750.03", "PT4712.01"} <= tags
    assert {"T4750", "P4711"} <= {i["tag"] for i in sheet["items"] if i["kind"] == "equipment"}


def test_projection_is_valid_plant(sheet):
    assert validate(as_plant(sheet)) == []


def test_positions_inside_sheet(sheet):
    for i in sheet["items"]:
        x0, y0, x1, y1 = i["position"]["bbox"]
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1, i["tag"]


def test_roundtrip_unchanged_is_identical(ref, sheet):
    result = export_sheet(sheet, ref)
    assert c14n_objects(result.xml) == c14n_objects(ref)
    assert result.report == []


def test_reprojection_keeps_uids(ref, sheet):
    again = project(ref, drawing_number="C01", existing=sheet)
    assert diff_plants(as_plant(sheet), as_plant(again))["changed"] == []
    assert {o["uid"] for o in again["items"]} == {o["uid"] for o in sheet["items"]}


def test_edit_roundtrip(ref, sheet, clone):
    """Insert one valve by hand (Task 6 replaces this with insert_in_line), export, re-project."""
    edited = clone(sheet)
    line = next(ln for ln in edited["lines"] if len(ln["path"]) == 1 and ln["from"].get("item"))
    new = {
        "uid": "01JF3KA0000000007Q2M9XK4BD",
        "kind": "piping_component",
        "class": "BallValve",
        "tag": "V-120",
        "position": {"bbox": [0.5, 0.5, 0.52, 0.52]},
        "provenance": {"source": "moc-edit"},
    }
    edited["items"].append(new)
    line["path"] = [new["uid"], *line["path"]]
    out = export_sheet(edited, ref)
    assert validate_bytes(out.xml).ok
    again = project(out.xml, drawing_number="C01", existing=edited)
    d = diff_plants(as_plant(edited), as_plant(again))
    moved = [c for c in d["changed"] if c["uid"] == new["uid"] and set(c["fields"]) == {"position"}]
    others = [c for c in d["changed"] if c not in moved]
    assert others == [] and all(v == [] for v in d["added"].values())
    for c in moved:  # symbol contain-fit may shrink the box; the centre must stay put
        (a0, b0, a1, b1), (c0, d0, c1, d1) = (f["bbox"] for f in c["fields"]["position"])
        assert abs((a0 + a1) / 2 - (c0 + c1) / 2) < 0.005 and abs((b0 + b1) / 2 - (d0 + d1) / 2) < 0.005
    seg_id = line["dexpi_id"]
    src = etree.fromstring(ref)
    seg = src.find(f".//Object[@id='{seg_id}']")
    tree = src.getroottree()
    allowed = {tree.getpath(seg)} | {tree.getpath(a) for a in seg.iterancestors("Object")}
    allowed |= {tree.getpath(p) for p in seg.findall("Components[@property='Connections']/Object")}
    for container in ("Core/Diagram.Diagram", "Core/Diagram.ShapeCatalogue"):  # gain the new symbol
        c = next(o for o in src.iter("Object") if o.get("type") == container)
        allowed |= {tree.getpath(c)} | {tree.getpath(a) for a in c.iterancestors("Object")}
    after = c14n_objects(out.xml)
    changed = [o for o in src.iter("Object") if etree.tostring(o, method="c14n") not in after]
    assert changed and all(tree.getpath(o) in allowed for o in changed), [o.get("id") for o in changed]


def test_import_rejects_non_201():
    with pytest.raises(WrongDexpiVersion) as e:
        project(b'<PlantModel><PlantInformation SchemaVersion="4.1.1"/></PlantModel>', drawing_number="X")
    assert str(e.value) == "This file is DEXPI 1.x; only 2.0.1 is supported for now."


def test_mint_dexpi_id():
    assert mint_dexpi_id("OperatedValve", "01JF3KA0000000007Q2M9XK4BD") == "OperatedValve_7Q2M9XK4BD"


@pytest.fixture(scope="module")
def clone():
    import copy

    return copy.deepcopy
