"""AC4: an independent reader (pyDEXPI 2.1.0, test-only, AGPL, never shipped) reads our exports."""

import copy
from pathlib import Path

import pytest

from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.dexpi.project import project

pydexpi_loaders = pytest.importorskip("pydexpi.loaders")
REF = Path(__file__).resolve().parents[2] / "examples" / "dexpi-reference-pid.xml"


def counts(xml: bytes) -> tuple[int, int, int]:
    cm = pydexpi_loaders.load_xml_bytes(xml).conceptualModel
    return (
        len(cm.taggedPlantItems),
        len(cm.processInstrumentationFunctions),
        sum(len(s.segments) for s in cm.pipingNetworkSystems),
    )


def test_pydexpi_reads_edited_export():
    ref = REF.read_bytes()
    sheet = copy.deepcopy(project(ref, drawing_number="C01"))
    line = next(ln for ln in sheet["lines"] if len(ln["path"]) == 1 and ln["from"].get("item"))
    new = {
        "uid": "01JF3KA0000000007Q2M9XK4BD",
        "kind": "piping_component",
        "class": "BallValve",
        "tag": "V-120",
        "position": {"bbox": [0.5, 0.5, 0.52, 0.52]},
        "provenance": {"source": "moc-edit"},
    }
    sheet["items"].append(new)
    line["path"] = [new["uid"], *line["path"]]
    eq, pifs, segs = counts(export_sheet(sheet, ref).xml)
    assert eq == sum(i["kind"] == "equipment" for i in sheet["items"])
    assert pifs == sum(i["class"] == "ProcessInstrumentationFunction" for i in sheet["items"])
    assert segs == len(sheet["lines"])
