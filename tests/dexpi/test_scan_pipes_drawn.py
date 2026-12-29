"""A scanned or PDF sheet exports its pipes as drawn lines, so the drawing view shows the piping (real-sheet benchmark)."""

import copy
import json
from pathlib import Path

import pytest
from lxml import etree

from schemantics_skills.dexpi.geometry import read_sheet
from schemantics_skills.dexpi.overlay import export_sheet
from schemantics_skills.importers.pidkg import from_pidkg

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pidkg" / "mini_plant"


@pytest.fixture
def page():
    return json.loads((FIX / "extract/page_01.json").read_text())


def _drawn_pipes(xml: bytes) -> dict[str, list]:
    """Segment id -> drawn points, for every connector line that represents a piping segment."""
    root = etree.fromstring(xml)
    segments = {o.get("id") for o in root.iter("Object") if o.get("type") == "Plant/Piping.PipingNetworkSegment"}
    sheet = read_sheet(root)
    return {p.owner: p.points for p in sheet.primitives if p.extra.get("connector") and p.owner in segments}


def test_every_pipe_is_drawn_even_without_a_read_route(page):
    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    drawn = _drawn_pipes(export_sheet(sheet, None).xml)
    assert len(drawn) == len(sheet["lines"])
    assert all(len(pts) >= 2 for pts in drawn.values())


def test_a_read_route_is_drawn_as_read(page):
    p = copy.deepcopy(page)
    route = [[0.10, 0.50], [0.10, 0.70], [0.40, 0.70]]
    p["lines"][0]["route"] = route
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    drawn = _drawn_pipes(export_sheet(sheet, None).xml)
    # the first line's drawing follows the read corners (millimetres on the A1 sheet, y down)
    first = next(iter(drawn.values()))
    assert len(first) == len(route)
    xs = [x for x, _ in first]
    assert xs[0] == pytest.approx(xs[1]) and xs[2] > xs[1]


def test_drawing_uses_the_exported_symbols_not_stand_ins(page):
    """Every item and pipe in the drawing view comes from the DEXPI export, so shapes, sizes and pipes match it."""
    from schemantics_skills.dexpi.graphics.svg import render_svg

    sheet = from_pidkg(None, page, drawing_rel="drawings/mini.pdf")
    svg = render_svg(export_sheet(sheet, None).xml, sheet)
    assert "data-generated" not in svg
    for ln in sheet["lines"]:
        assert f'data-uid="{ln["uid"]}"' in svg and 'class="pipe"' in svg


def _texts(svg: str) -> list[tuple[str, float, float, float]]:
    import re

    out = []
    for m in re.finditer(r'<text x="([\d.]+)" y="([\d.]+)" font-size="([\d.]+)"[^>]*>([^<]*)</text>', svg):
        out.append((m.group(4), float(m.group(1)), float(m.group(2)), float(m.group(3))))
    return out


def test_tags_are_drawn_and_do_not_collide_in_a_dense_row(page):
    """P-201's SCADA row: bubbles side by side, each a different tag. Every tag shows; no two labels overlap."""
    from schemantics_skills.dexpi.graphics.svg import render_svg

    p = copy.deepcopy(page)
    row = [f"YI-04011{n}" for n in range(6)]
    for n, tag in enumerate(row):
        x = 0.30 + n * 0.021
        p["instruments"].append({"id": tag, "tag": tag, "location": "scada", "bbox": [x, 0.20, x + 0.02, 0.23]})
    p["equipment"].append({"id": "P-9", "tag": "P-9", "kind": "centrifugal_pump", "bbox": [0.30, 0.25, 0.32, 0.27]})
    p["equipment"].append({"id": "P-10", "tag": "P-10", "kind": "centrifugal_pump", "bbox": [0.33, 0.25, 0.35, 0.27]})
    sheet = from_pidkg(None, p, drawing_rel="drawings/mini.pdf")
    svg = render_svg(export_sheet(sheet, None).xml, sheet)
    texts = _texts(svg)
    shown = " ".join(t for t, *_ in texts)
    for tag in row:  # an instrument bubble shows its letters and number, as on the sheet
        assert tag.split("-")[1] in shown
    assert "P-9" in shown and "P-10" in shown

    def box(t):
        text, x, y, fs = t
        w = len(text) * fs * 0.6
        return (x - w / 2, y - fs / 2, x + w / 2, y + fs / 2)

    boxes = [box(t) for t in texts]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]), (a, b)
