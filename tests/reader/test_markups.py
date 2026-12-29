"""Marked subsystems: the coloured areas on a commissioning print are found and kept per page."""

import json

import pytest
from PIL import Image, ImageChops, ImageDraw

from schemantics_skills.cli import main
from schemantics_skills.reader.markups import find_marker_areas

GREEN, PINK = (90, 200, 90), (255, 120, 200)
GREEN_BOX, PINK_BOX = (200, 200, 900, 700), (1300, 800, 2100, 1400)
SIZE = (2400, 1600)


def marked_page():
    """Black linework and tags, two highlighted areas multiplied over them, and a thin red CAD line."""
    img = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(img)
    for y in range(100, SIZE[1], 150):
        d.line([(50, y), (SIZE[0] - 50, y)], fill="black", width=3)
        for x in range(100, SIZE[0] - 100, 300):
            d.ellipse([x, y - 40, x + 60, y + 20], outline="black", width=3)
    d.line([(50, 1500), (2350, 1500)], fill=(220, 0, 0), width=3)
    marker = Image.new("RGB", SIZE, "white")
    md = ImageDraw.Draw(marker)
    md.rectangle(GREEN_BOX, fill=GREEN)
    md.rectangle(PINK_BOX, fill=PINK)
    return ImageChops.darker(img, marker)


def norm(box):
    return [box[0] / SIZE[0], box[1] / SIZE[1], box[2] / SIZE[0], box[3] / SIZE[1]]


def test_two_highlighted_areas_are_found_with_their_colours():
    areas = find_marker_areas(marked_page())
    assert sorted(a["colour"] for a in areas) == ["green", "pink"]
    for a in areas:
        want = norm(GREEN_BOX if a["colour"] == "green" else PINK_BOX)
        assert a["bbox"] == pytest.approx(want, abs=0.01)
        assert a["label"] == ""


def test_a_clean_page_has_no_marked_areas():
    img = Image.new("RGB", SIZE, "white")
    ImageDraw.Draw(img).line([(50, 800), (2350, 800)], fill=(220, 0, 0), width=4)
    assert find_marker_areas(img) == []


def test_a_stamp_is_not_a_marked_area():
    """A red stamp (outlined box and text) is ink, not a filled highlight."""
    img = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(img)
    d.rectangle([1600, 1200, 2200, 1450], outline=(220, 0, 0), width=4)
    for k, y in enumerate(range(1230, 1420, 45)):
        d.text((1630, y), f"CERTIFIED AS BUILT {k}" * 2, fill=(220, 0, 0), font_size=36)
    assert find_marker_areas(img) == []


def test_render_writes_the_marked_areas_beside_the_tiles(tmp_path):
    pdf, work = tmp_path / "marked.pdf", tmp_path / "work"
    marked_page().save(pdf, resolution=200)
    assert main(["read", "probe", str(pdf), "--work", str(work)]) == 0
    assert main(["read", "render", str(work), "--no-auto-rotate", "--long-edge", "2400"]) == 0
    markups = json.loads((work / "pages" / "page_01" / "markups.json").read_text())
    assert sorted(a["colour"] for a in markups["areas"]) == ["green", "pink"]
    assert all(a["id"] for a in markups["areas"])
