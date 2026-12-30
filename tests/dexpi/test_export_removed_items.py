"""Removing an item that sits on a pipe: the exported DEXPI file is valid, and the pipe runs straight through."""

import contextlib
import io
from pathlib import Path

import pytest
from lxml import etree

from schemantics.change import ops
from schemantics.cli import main
from schemantics.dexpi.overlay import export_sheet
from schemantics.dexpi.project import project
from schemantics.dexpi.xml import data_points, index_ids, parse, refs
from schemantics.model.plant import Plant

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
REL = "units/area-47/123-a93.plant.yaml"


@pytest.fixture(scope="module")
def imported(tmp_path_factory):
    root = tmp_path_factory.mktemp("removed") / "plant"
    with contextlib.redirect_stdout(io.StringIO()):
        main(["init", "Demo", "--root", str(root)])
        main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)])
    return root


@pytest.fixture
def plant(imported, tmp_path):
    import shutil

    return Path(shutil.copytree(imported, tmp_path / "plant"))


def sheet_of(root):
    return Plant.load(root).sheets[REL]


def on_pipes(sheet):
    """Items in the middle of a pipe: the ones the remove command accepts."""
    ends = {ln[e].get("item") for ln in sheet["lines"] for e in ("from", "to")}
    items = {i["uid"]: i for i in sheet["items"]}
    mid = [u for ln in sheet["lines"] for u in ln["path"] if u not in ends]
    return [items[u] for u in dict.fromkeys(mid) if items[u]["kind"] == "piping_component"]


def export(root):
    result = export_sheet(sheet_of(root), REF.read_bytes())  # raises ExportInvalid when the file is not valid DEXPI
    return parse(result.xml), result


def drawn(root_el):
    """Every drawn pipe (not signal lines) as its corner points, ends included."""
    ids = index_ids(root_el)
    at = lambda i: data_points(ids[i], "Position")[0]  # noqa: E731
    lines = [o for o in root_el.iter("Object") if o.get("type") == "Core/Diagram.ConnectorLine"]
    ends = [(refs(c, "Source")[0], data_points(c, "InnerPoints"), refs(c, "Target")[0]) for c in lines]
    pipe_end = "Plant/Diagram.PipingNodePosition"
    return [[at(a), *mid, at(b)] for a, mid, b in ends if ids[a].get("type") == ids[b].get("type") == pipe_end]


def node_points(root_el, item_id):
    """Where the pipes connect to an item, as drawn."""
    nodes = {n.get("id") for n in index_ids(root_el)[item_id].iter("Object") if n.get("type").endswith("PipingNode")}
    places = [o for o in root_el.iter("Object") if o.get("type") == "Plant/Diagram.PipingNodePosition"]
    return {data_points(p, "Position")[0] for p in places if set(refs(p, "Node")) & nodes}


def shape(sheet):
    """What is on the drawing and how it is connected, by DEXPI id."""
    did = {o["uid"]: o.get("dexpi_id") for k in ("items", "lines") for o in sheet[k]}
    lines = {did[ln["uid"]]: [did[u] for u in ln["path"]] for ln in sheet["lines"]}
    signals = {(did.get(s["from"]), did.get(s["to"])) for s in sheet["signals"]}
    loops = {frozenset(did.get(m["uid"]) for m in lp["members"]) for lp in sheet["loops"]}
    return {did[i["uid"]] for i in sheet["items"]}, lines, signals, loops


def test_the_example_has_several_items_to_remove(plant):
    assert len(on_pipes(sheet_of(plant))) >= 4


@pytest.mark.parametrize("n", range(4))
def test_one_removed_item_leaves_a_valid_file_that_reads_back_the_same(plant, n):
    item = on_pipes(sheet_of(plant))[n]
    source = etree.fromstring(REF.read_bytes())
    before, places = drawn(source), node_points(source, item["dexpi_id"])
    ops.remove(plant, ref=item["uid"])
    xml, result = export(plant)
    sheet = sheet_of(plant)
    back = project(result.xml, drawing_number="123/A93", existing=sheet)
    assert shape(back) == shape(sheet)
    assert f"#{item['dexpi_id']}".encode() not in result.xml
    # the pipes drawn up to it and away from it became one, through where the item was; the rest are untouched
    after = drawn(xml)
    touched = [pts for pts in before if {pts[0], pts[-1]} & places]
    (joined,) = [pts for pts in after if pts not in before]
    assert touched and places <= set(joined)
    assert {p for pts in touched for p in pts} <= set(joined)
    assert [pts for pts in before if pts not in touched] == [pts for pts in after if pts != joined]
    assert result.report == []  # everything about the removal is in the file


def test_all_of_them_at_once(plant):
    for item in on_pipes(sheet_of(plant)):
        ops.remove(plant, ref=item["uid"])
    _, result = export(plant)
    sheet = sheet_of(plant)
    assert shape(project(result.xml, drawing_number="123/A93", existing=sheet)) == shape(sheet)


def test_a_valve_takes_its_actuator_with_it_and_leaves_the_others(plant):
    ops.remove(plant, ref="HV4750.01")
    xml, _ = export(plant)
    systems = [o.get("id") for o in xml.iter("Object") if o.get("type") == "Plant/Instrumentation.ActuatingSystem"]
    assert systems == ["ActuatingSystem1", "ActuatingSystem3"]


def test_a_valve_replaced_by_another_in_one_change(plant):
    ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    ops.remove(plant, ref="HV4750.01")
    _, result = export(plant)
    sheet = sheet_of(plant)
    back = project(result.xml, drawing_number="123/A93", existing=sheet)
    assert "V-120" in {i.get("tag") for i in back["items"]}
    assert "HV4750.01" not in {i.get("tag") for i in back["items"]}
