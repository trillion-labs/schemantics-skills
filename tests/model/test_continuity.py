"""Size and piping-class continuity: do connected pipes, valves, reducers and branches agree (#26)?"""

import copy
import json
from pathlib import Path

import pytest

from schemantics_skills.cli import main
from schemantics_skills.model.check import check_plant
from schemantics_skills.model.plant import Plant
from schemantics_skills.model.validate import validate
from tests.conftest import U, minimal_sheet

REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"
RULES = {"class_break_unmarked", "valve_larger_than_line", "reducer_mismatch", "branch_larger_than_header"}
ENDS = [U(7), U(8), U(9)]


def item(n, cls, size=None, **extra):
    out = {"uid": U(n), "kind": "piping_component", "class": cls, "tag": f"X-{n}", "provenance": {"source": "manual"}}
    out["position"] = {"bbox": [0.4, 0.4, 0.42, 0.42]}
    return {**out, **({"size": size} if size else {}), **extra}


def pipe(n, frm, to, path=(), size=None, spec=None):
    ref = lambda r: r if isinstance(r, dict) else {"boundary" if r in ENDS else "item": r}  # noqa: E731
    out = {"uid": U(n), "line_number": f"L-{n}", "from": ref(frm), "to": ref(to), "path": [U(p) for p in path]}
    out |= {"flow_direction": "shown", "provenance": {"source": "manual"}}
    return {**out, **({"size": size} if size else {}), **({"spec": spec} if spec else {})}


def found(items, lines, annotations=None):
    s = copy.deepcopy(minimal_sheet())
    s["items"], s["lines"] = items, lines
    if annotations:
        s["annotations"] = annotations
    s["boundaries"] = [{"uid": e, "name": "EDGE", "direction": "sink"} for e in ENDS]
    plant = Plant(
        index={
            "schema_version": 1,
            "plant": {"uid": U(9999), "name": "t"},
            "units": [{"id": "u", "name": "u", "sheets": ["units/u/a.plant.yaml"]}],
        },
        sheets={"units/u/a.plant.yaml": s},
    )
    assert validate(plant) == []
    problems = [p for p in check_plant(plant) if p["rule"] in RULES]
    assert all(p["severity"] == "warning" for p in problems)
    return [(p["rule"], p["uid"]) for p in problems]


A, B, C = ENDS


# --- piping class


def two_pipes(spec1, spec2, joint="GateValve", **extra):
    items = [item(20, joint, **extra)]
    return found(items, [pipe(30, A, U(20), [20], spec=spec1), pipe(31, U(20), B, spec=spec2)])


def test_a_class_change_without_a_marker():
    assert two_pipes("A1", "B2") == [("class_break_unmarked", U(20))]
    assert two_pipes("A1", "a1 ") == []
    assert two_pipes("A1", None) == []


def test_a_marked_class_change_is_fine():
    assert two_pipes("A1", "B2", "PropertyBreak") == []
    items = [item(20, "GateValve"), item(21, "PropertyBreak")]
    assert found(items, [pipe(30, A, U(20), [21, 20], spec="A1"), pipe(31, U(20), B, spec="B2")]) == []


def test_a_marker_for_something_else_does_not_count():
    assert two_pipes("A1", "B2", "PropertyBreak", attributes={"breaks": "InsulationBreak"}) != []
    assert two_pipes("A1", "B2", "PropertyBreak", attributes={"breaks": "PipingClassBreak, InsulationBreak"}) == []


@pytest.mark.parametrize(
    "kind,on,marked",
    [
        ("spec_break", 30, True),  # on one of the two pipes
        ("spec_break", 20, True),  # on the valve between them
        ("spec_break", 32, False),  # on another pipe
        ("spec_break", None, False),  # not known where it belongs
        ("note_ref", 30, False),
    ],
)
def test_a_spec_break_kept_as_a_note_counts_where_it_is_attached(kind, on, marked):
    note = {"uid": U(50), "kind": kind, "text": "A1 / B2", "bbox": [0.4, 0.3, 0.45, 0.32]}
    if on:
        note["attached_to"] = U(on)
    lines = [pipe(30, A, U(20), [20], spec="A1"), pipe(31, U(20), B, spec="B2"), pipe(32, A, C, spec="A1")]
    got = found([item(20, "GateValve")], lines, [note])
    assert got == ([] if marked else [("class_break_unmarked", U(20))])


def test_a_class_change_at_a_branch():
    lines = [pipe(30, A, B, [20], spec="A1"), pipe(31, {"line": U(30), "after": U(20)}, C, spec="B2")]
    assert found([item(20, "PipeTee")], lines) == [("class_break_unmarked", U(31))]


def test_classes_may_differ_across_equipment():
    pump = {**item(20, "CentrifugalPump"), "kind": "equipment"}
    assert found([pump], [pipe(30, A, U(20), spec="A1"), pipe(31, U(20), B, spec="B2")]) == []


# --- valve size


@pytest.mark.parametrize(
    "valve,line,fires",
    [
        ('6"', '4"', True),
        ('4"', '4"', False),
        ('3"', '4"', False),
        ('1 1/2"', '1"', True),
        ('1-1/2"', "DN 40", False),
        ("DN 150", '4"', True),
        ("DN100", '4"', False),
        ("6", "4", True),
        ("6", '4"', True),
        ("10", "1/2", True),
        ("1/2", "10", False),
        ("10", "8", True),
        ("100", "4", False),
        ("10", "DN 150", False),
        ("100", '4"', False),  # a bare 100 is DN 100, not 100 inches
        (None, '4"', False),
        ('6"', None, False),
        ("see note", '4"', False),
    ],
)
def test_valve_against_its_pipe(valve, line, fires):
    got = found([item(20, "GateValve", valve)], [pipe(30, A, B, [20], size=line)])
    assert got == ([("valve_larger_than_line", U(20))] if fires else [])


def test_a_valve_between_two_pipes_may_match_the_larger():
    items = [item(20, "GateValve", '4"')]
    assert found(items, [pipe(30, A, U(20), [20], size='3"'), pipe(31, U(20), B, size='4"')]) == []
    assert found(items, [pipe(30, A, U(20), [20], size='3"'), pipe(31, U(20), B)]) == []  # one side unknown


# --- reducers


@pytest.mark.parametrize(
    "size,left,right,fires",
    [
        ("6x4", '6"', '4"', False),
        ('4"x6"', '6"', '4"', False),
        ("150x100", '6"', "DN 100", False),
        ("6x4", '6"', '3"', True),
        ("6x4", '6"', '6"', True),
        ("6x4", '6"', None, False),
        ("6x4", '8"', None, True),
        (None, '6"', '3"', False),
        ('6"', '6"', '4"', False),  # only one size given: nothing to compare
    ],
)
def test_reducer_between_two_pipes(size, left, right, fires):
    items = [item(20, "PipeReducer", size)]
    got = found(items, [pipe(30, A, U(20), [20], size=left), pipe(31, U(20), B, size=right)])
    assert got == ([("reducer_mismatch", U(20))] if fires else [])


@pytest.mark.parametrize(
    "first,second,line,fires",
    [
        ("12x10", "10x12", '12"', False),
        ("12x10", "10x12", '10"', False),  # the number may give the size between them
        ("12x10", "8x6", '12"', True),  # they don't meet
        ("12x10", "10x12", '14"', True),
        ("12x10", None, '14"', False),
    ],
)
def test_reducers_around_a_flowmeter(first, second, line, fires):
    meter = {**item(21, "InlineMeasuringElement"), "kind": "instrument", "location": "field"}
    items = [item(20, "PipeReducer", first), meter, item(22, "PipeReducer", second)]
    got = found(items, [pipe(30, A, B, [20, 21, 22], size=line)])
    assert got == ([("reducer_mismatch", U(20))] if fires else [])


def test_a_valve_beside_a_reducer_may_have_either_size():
    items = [item(20, "PipeReducer", "4x6"), item(21, "GateValve", '6"')]
    assert found(items, [pipe(30, A, B, [20, 21], size='4"')]) == []
    items[1]["size"] = '8"'
    assert found(items, [pipe(30, A, B, [20, 21], size='4"')]) == [("valve_larger_than_line", U(21))]


# --- branches


@pytest.mark.parametrize(
    "branch,header,fires", [('6"', '4"', True), ('4"', '4"', False), ('2"', '4"', False), ('6"', None, False)]
)
def test_branch_against_its_header(branch, header, fires):
    lines = [pipe(30, A, B, [20], size=header), pipe(31, {"line": U(30), "after": U(20)}, C, size=branch)]
    got = found([item(20, "PipeTee")], lines)
    assert got == ([("branch_larger_than_header", U(31))] if fires else [])


def test_a_pipe_that_ends_at_the_tee_is_not_a_header():
    """DEXPI files cut a run at every tee: the pipe that owns the tee can be the small one."""
    lines = [pipe(30, A, U(20), [20], size='2"'), pipe(31, {"line": U(30), "after": U(20)}, C, size='4"')]
    assert found([item(20, "PipeTee")], lines) == []


# --- keeping the drawing's own markers

BREAK = """<Object id="PropertyBreak1" type="Plant/Piping.PropertyBreak">{kind}</Object>"""
KIND = """<Data property="PipingClassBreak">
  <DataReference data="Plant/Enumerations.PipingClassBreakClassification.PipingClassBreak"/></Data>"""


@pytest.fixture
def marked(tmp_path):
    """The example drawing with a spec-break marker beside check valve C2, where its class changes."""
    src = tmp_path / "marked.xml"
    at = '<Object id="SwingCheckValve1"'
    xml = REF.read_text()
    assert xml.count(at) == 1
    src.write_text(xml.replace(at, BREAK.format(kind=KIND) + at))
    return src


def imported(tmp_path, src):
    root = tmp_path / "plant"
    main(["init", "Demo", "--root", str(root)])
    assert main(["import-dexpi", str(src), "--unit", "a", "--root", str(root)]) == 0
    return root


def breaks(root, capsys):
    capsys.readouterr()
    main(["check", "--root", str(root), "--json"])
    return {p["name"] for p in json.loads(capsys.readouterr().out)["problems"] if p["rule"] == "class_break_unmarked"}


def test_the_example_drawing_has_unmarked_class_changes(tmp_path, capsys):
    names = breaks(imported(tmp_path, REF), capsys)
    assert "C2" in names


def test_a_marker_in_a_dexpi_file_is_kept_and_counts(tmp_path, marked, capsys):
    root, out = imported(tmp_path, marked), tmp_path / "out.xml"
    assert validate(Plant.load(root)) == []
    (sheet,) = Plant.load(root).sheets.values()
    (mark,) = [i for i in sheet["items"] if i["class"] == "PropertyBreak"]
    assert mark["attributes"] == {"breaks": "PipingClassBreak"}
    assert "C2" not in breaks(root, capsys)
    assert main(["export", "123/A93", "-o", str(out), "--root", str(root)]) == 0
    assert out.read_bytes() == marked.read_bytes()


def test_a_plant_imported_before_markers_were_kept_does_not_lose_them(marked):
    from schemantics_skills.dexpi.overlay import export_sheet
    from schemantics_skills.dexpi.project import project

    old = project(marked.read_bytes(), drawing_number="123/A93")
    (mark,) = [i["uid"] for i in old["items"] if i["class"] == "PropertyBreak"]
    old["items"] = [i for i in old["items"] if i["uid"] != mark]
    for ln in old["lines"]:
        ln["path"] = [p for p in ln["path"] if p != mark]
    result = export_sheet(old, marked.read_bytes())
    assert result.xml == marked.read_bytes()
    assert any("break" in line for line in result.report)


def test_an_engineer_can_add_the_marker(tmp_path, capsys):
    root = imported(tmp_path, REF)
    (sheet,) = Plant.load(root).sheets.values()
    c2 = next(i["uid"] for i in sheet["items"] if i["class"] == "SwingCheckValve")
    line = next(ln["uid"] for ln in sheet["lines"] if c2 in ln["path"])
    add = ["change", "insert-in-line", "--line", line, "--after", c2, "--class", "PropertyBreak", "--root", str(root)]
    capsys.readouterr()
    assert main(add) == 0, capsys.readouterr().out
    assert "C2" not in breaks(root, capsys)
    assert main(["export", "123/A93", "-o", str(tmp_path / "o.xml"), "--root", str(root)]) == 0
    assert "Plant/Piping.PropertyBreak" in (tmp_path / "o.xml").read_text()


def test_a_marker_read_from_a_scan():
    from schemantics_skills.reader.ontology import COMPONENT_DEXPI

    assert COMPONENT_DEXPI["spec_break"] == "PropertyBreak"
