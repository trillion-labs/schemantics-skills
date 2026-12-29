from pathlib import Path

import pytest

from schemantics_skills.change import ops
from schemantics_skills.cli import main
from schemantics_skills.model.lock import PlantBusy, plant_lock
from schemantics_skills.model.plant import Plant, UnknownRef
from schemantics_skills.model.sources import SourceModified
from schemantics_skills.strings import BANNED

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


@pytest.fixture
def plant(tmp_path):
    root = tmp_path / "plant"
    assert main(["init", "Demo", "--root", str(root)]) == 0
    assert main(["import-dexpi", str(REF), "--unit", "area-47", "--root", str(root)]) == 0
    return root


def item(root, tag):
    p = Plant.load(root)
    return p.by_uid()[p.resolve(tag)][2]


def line_with(root, tag):
    p = Plant.load(root)
    uid = p.resolve(tag)
    return next(o for _, t, o in p.objects() if t == "line" and uid in o["path"])


def test_insert_in_line_after_tag(plant):
    before = line_with(plant, "HV4750.01")["path"]
    d = ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    new_uid = d["added"]["items"][0]["uid"]
    assert [c["fields"] for c in d["changed"]] == [{"path": [before, [*before, new_uid]]}]
    assert item(plant, "V-120")["class"] == "BallValve"


def test_inserted_symbol_follows_pipe_direction(plant):
    ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    host, new = item(plant, "HV4750.01")["position"]["bbox"], item(plant, "V-120")["position"]
    vertical = (host[3] - host[1]) > (host[2] - host[0])
    assert new.get("rotation", 0) == (90 if vertical else 0)


def test_loose_tag_resolves(plant):
    d = ops.insert_in_line(plant, line="hv 4750.01", after="Hv_4750.01", cls="BallValve", tag="V-121")
    assert len(d["added"]["items"]) == 1


def test_unknown_anchor_message(plant, capsys):
    before = (plant / "units/area-47/123-a93.plant.yaml").read_bytes()
    with pytest.raises(UnknownRef):
        ops.add_item(plant, cls="BallValve", kind="piping_component", tag="X", near="XV-999")
    assert (
        main(["change", "add-item", "--class", "Tank", "--kind", "equipment", "--near", "XV-999", "--root", str(plant)])
        == 1
    )
    assert "No item XV-999 in this plant" in capsys.readouterr().out
    assert (plant / "units/area-47/123-a93.plant.yaml").read_bytes() == before


def test_add_item_does_not_overlap(plant):
    d = ops.add_item(
        plant,
        cls="ProcessInstrumentationFunction",
        kind="instrument",
        tag="LSHH-4750.10",
        near="T4750",
        location="field",
        measures="T4750",
    )
    uid = d["added"]["items"][0]["uid"]
    p = Plant.load(plant)
    new = p.by_uid()[uid][2]["position"]["bbox"]
    for _, t, o in p.objects():
        if t == "item" and o["uid"] != uid:
            b = o["position"]["bbox"]
            assert not (new[0] < b[2] and b[0] < new[2] and new[1] < b[3] and b[1] < new[3]), o.get("tag")


def test_add_signal_trip(plant):
    ops.add_item(
        plant,
        cls="ProcessInstrumentationFunction",
        kind="instrument",
        tag="LSHH-4750.10",
        near="T4750",
        location="field",
        measures="T4750",
    )
    d = ops.add_signal(plant, frm="LSHH-4750.10", to="HV4750.01", type="electrical", purpose="trip")
    s = Plant.load(plant).by_uid()[d["added"]["signals"][0]["uid"]][2]
    assert s["purpose"] == "trip" and s["to"] == Plant.load(plant).resolve("HV4750.01")


def test_remove_rejoins_path(plant):
    ops.insert_in_line(plant, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    path_with = line_with(plant, "V-120")["path"]
    ops.remove(plant, ref="V-120")
    assert line_with(plant, "HV4750.01")["path"] == [u for u in path_with if u != path_with[-1]]


def test_remove_equipment_with_lines_refused(plant):
    with pytest.raises(ops.ChangeRefused):
        ops.remove(plant, ref="T4750")


def test_set_attribute_tag_is_change(plant):
    d = ops.set_attribute(plant, ref="P4711", key="tag", value="P4711A")
    assert d["changed"][0]["fields"] == {"tag": ["P4711", "P4711A"]}


def test_move_regenerates_graphics_on_export(plant, tmp_path):
    ops.move(plant, ref="HV4750.01", dx=0.05, dy=0.0)
    out = tmp_path / "out.xml"
    assert main(["export", "123/A93", "-o", str(out), "--root", str(plant)]) == 0
    from schemantics_skills.dexpi.project import project

    again = project(
        out.read_bytes(),
        drawing_number="123/A93",
        existing=Plant.load(plant).sheets["units/area-47/123-a93.plant.yaml"],
    )
    moved = next(i for i in again["items"] if i["tag"] == "HV4750.01")["position"]["bbox"]
    want = item(plant, "HV4750.01")["position"]["bbox"]
    assert abs((moved[0] + moved[2]) / 2 - (want[0] + want[2]) / 2) < 0.005


def test_ops_refuse_when_busy(plant):
    with plant_lock(plant):
        with pytest.raises(PlantBusy):
            ops.set_attribute(plant, ref="P4711", key="tag", value="P1")


def test_ops_refuse_modified_source(plant):
    src = plant / "units/area-47/123-a93.dexpi-source.xml"
    src.write_bytes(src.read_bytes() + b" ")
    with pytest.raises(SourceModified):
        ops.set_attribute(plant, ref="P4711", key="tag", value="P1")


def test_cli_insert_wording(plant, capsys):
    assert (
        main(
            [
                "change",
                "insert-in-line",
                "--line",
                "HV4750.01",
                "--after",
                "HV4750.01",
                "--class",
                "BallValve",
                "--tag",
                "V-120",
                "--root",
                str(plant),
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "V-120" in out and not BANNED.search(out)


def test_inserted_valve_goes_between_its_neighbours_without_covering_them(tmp_path):
    """Real-sheet benchmark: a valve inserted after a flowmeter landed on top of the meter's bubble."""
    import shutil

    mini = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"
    work = tmp_path / "work"
    shutil.copytree(mini / "extract", work / "extract")
    (work / "extract" / "page_02.json").unlink()
    pdf = tmp_path / "PID-100.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    root = tmp_path / "plant"
    assert main(["init", "T", "--root", str(root)]) == 0
    assert main(["import-pages", str(work), "--unit", "u", "--drawing", str(pdf), "--root", str(root)]) == 0
    ops.insert_in_line(root, line="FT-101", after="FT-101", cls="BallValve", tag="V-9")
    ft, new = item(root, "FT-101")["position"]["bbox"], item(root, "V-9")["position"]["bbox"]
    fv = item(root, "FV-101")["position"]["bbox"]

    def overlaps(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    assert not overlaps(new, ft) and not overlaps(new, fv)
    assert ft[2] <= new[0] and new[2] <= fv[0]  # on the pipe, between the two


def test_add_item_at_a_drawn_box(plant, capsys):
    """An instrument the reader missed goes exactly where the engineer drew it."""
    args = ["--class", "ProcessInstrumentationFunction", "--kind", "instrument", "--tag", "PI-901"]
    assert main(["change", "add-item", *args, "--bbox", "0.40,0.40,0.42,0.42", "--root", str(plant)]) == 0
    new = item(plant, "PI-901")
    assert new["position"]["bbox"] == [0.40, 0.40, 0.42, 0.42]
    assert new["provenance"]["source"] == "manual"  # drawn by an engineer, so never 'unconfirmed'


def test_insert_a_missed_valve_at_a_drawn_box(plant, capsys):
    """A missed valve goes into its pipe, at the box the engineer drew (taller than wide: turned)."""
    args = ["--line", "HV4750.01", "--class", "GateValve", "--tag", "HV-901"]
    assert main(["change", "insert-in-line", *args, "--bbox", "0.40,0.40,0.41,0.43", "--root", str(plant)]) == 0
    new = item(plant, "HV-901")
    assert new["position"] == {"bbox": [0.40, 0.40, 0.41, 0.43], "rotation": 90}
    assert new["provenance"]["source"] == "manual"
    assert new["uid"] in line_with(plant, "HV-901")["path"]


def test_add_item_needs_exactly_one_of_near_or_bbox(plant, capsys):
    base = ["change", "add-item", "--class", "GateValve", "--kind", "piping_component", "--root", str(plant)]
    with pytest.raises(SystemExit) as both:
        main([*base, "--near", "T4750", "--bbox", "0.4,0.4,0.42,0.42"])
    with pytest.raises(SystemExit) as neither:
        main(base)
    assert both.value.code == neither.value.code == 2


@pytest.mark.parametrize("box", ["0.4,0.4,0.42", "0.42,0.4,0.40,0.42", "0.9,0.9,1.2,0.95", "a,b,c,d"])
def test_add_item_refuses_a_box_off_the_sheet_or_inside_out(plant, capsys, box):
    before = Plant.load(plant).sheets
    code = main(
        [
            "change",
            "add-item",
            "--class",
            "GateValve",
            "--kind",
            "piping_component",
            "--bbox",
            box,
            "--root",
            str(plant),
        ]
    )
    assert code != 0
    assert Plant.load(plant).sheets == before


def test_add_item_at_a_box_refuses_a_duplicate_tag(plant, capsys):
    tag = next(i["tag"] for s in Plant.load(plant).sheets.values() for i in s["items"] if i.get("tag"))
    assert (
        main(
            [
                "change",
                "add-item",
                "--class",
                "ProcessInstrumentationFunction",
                "--kind",
                "instrument",
                "--tag",
                tag,
                "--bbox",
                "0.40,0.40,0.42,0.42",
                "--root",
                str(plant),
            ]
        )
        == 1
    )
