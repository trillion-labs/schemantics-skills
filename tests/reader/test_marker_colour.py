"""Marked-up prints: highlighter and coloured pen must not hide the drawing."""

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

import json

from schemantics_skills.cli import main
from schemantics_skills.reader import ocr
from schemantics_skills.reader.pdf import drop_marker_colour, probe_pdf, render_page

HIGHLIGHTS = {
    "yellow": (255, 240, 60),
    "green": (90, 200, 90),
    "pink": (255, 120, 200),
    "blue": (90, 170, 255),
    "dark green": (40, 140, 60),
}


def marked_sheet(colour, size=(600, 200)):
    """Black text and a line on white, with a marker stroke multiplied over the text."""
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("Arial.ttf", 48)
    except OSError:
        font = ImageFont.load_default(size=48)
    d.text((40, 60), "FT-101", fill="black", font=font)
    d.line([(0, 170), (600, 170)], fill=(128, 128, 128), width=4)
    marker = Image.new("RGB", size, "white")
    ImageDraw.Draw(marker).rectangle([20, 40, 330, 140], fill=colour)
    return ImageChops.darker(img, marker)


@pytest.mark.parametrize("name", HIGHLIGHTS)
def test_marker_becomes_white_and_ink_stays_dark(name):
    out = drop_marker_colour(marked_sheet(HIGHLIGHTS[name])).convert("L")
    assert out.getpixel((25, 45)) >= 235  # highlight with no ink under it
    assert out.getpixel((400, 60)) == 255  # paper
    assert out.getpixel((300, 170)) == pytest.approx(128, abs=3)  # grey linework untouched
    # Ink under the highlight: the darkest pixels in the highlighted text stay dark.
    assert out.crop((40, 60, 320, 130)).getextrema()[0] < 80


def test_scanned_page_keeps_its_colour(tmp_path):
    pdf = tmp_path / "scan.pdf"
    marked_sheet(HIGHLIGHTS["green"], size=(2400, 800)).save(pdf, resolution=200)
    (page,) = probe_pdf(str(pdf))
    assert page.page_class == "raster"
    img = render_page(str(pdf), 1, page.page_class)
    assert img.mode == "RGB"
    r, g, b = img.getpixel((round(img.width * 25 / 2400), round(img.height * 45 / 800)))
    assert g > r + 40 and g > b + 40  # still green


@pytest.mark.skipif(not ocr.available(), reason="OCR extra not installed")
def test_read_steps_find_a_highlighted_tag_on_a_scan(tmp_path):
    pdf, work = tmp_path / "marked.pdf", tmp_path / "work"
    marked_sheet(HIGHLIGHTS["dark green"], size=(2400, 800)).save(pdf, resolution=200)
    assert main(["read", "probe", str(pdf), "--work", str(work)]) == 0
    assert main(["read", "render", str(work), "--no-auto-rotate"]) == 0
    tile = next((work / "pages" / "page_01" / "tiles").glob("*.png"))
    assert Image.open(tile).mode == "RGB"  # Claude reads the colour tiles
    assert main(["read", "hints", str(work)]) == 0
    hints = json.loads((work / "hints" / "page_01.json").read_text())
    assert any("FT-101" in r["text"].replace(" ", "") for r in hints["runs"])


def test_a_tile_with_only_highlight_on_it_is_blank():
    from schemantics_skills.reader.pdf import ink_fraction

    tile = Image.new("RGB", (400, 400), "white")
    ImageDraw.Draw(tile).rectangle([150, 150, 250, 250], fill=HIGHLIGHTS["green"])
    assert ink_fraction(tile) == 0


def test_drawing_inside_a_broad_highlight_is_not_blank():
    """A subsystem highlight across most of a tile must not hide the drawing in it."""
    from schemantics_skills.reader.pdf import ink_fraction

    tile = Image.new("RGB", (1400, 1400), "white")
    d = ImageDraw.Draw(tile)
    for y in (300, 700, 1100):
        d.line([(200, y), (1200, y)], fill="black", width=3)
        d.ellipse([600, y - 60, 720, y + 60], outline="black", width=3)
    marker = Image.new("RGB", tile.size, "white")
    ImageDraw.Draw(marker).rectangle([0, 0, 1400, 1300], fill=HIGHLIGHTS["green"])
    marked = ImageChops.darker(tile, marker)
    assert ink_fraction(marked) == pytest.approx(ink_fraction(tile), rel=0.2)


def test_works_without_numpy(monkeypatch):
    """numpy only comes with the optional OCR extra; rendering must not need it."""
    from schemantics_skills.reader.pdf import ink_fraction

    monkeypatch.setitem(__import__("sys").modules, "numpy", None)
    sheet = marked_sheet(HIGHLIGHTS["green"])
    assert drop_marker_colour(sheet).convert("L").getpixel((25, 45)) >= 235
    assert ink_fraction(sheet) > 0


CAD_COLOURS = {
    "dark red": (112, 0, 0),
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "magenta": (255, 0, 255),
    "green": (0, 160, 0),
}


@pytest.mark.parametrize("name", CAD_COLOURS)
def test_coloured_linework_is_drawing_not_marker(name):
    """Coloured CAD lines and text are thin: they are part of the drawing."""
    from schemantics_skills.reader.pdf import ink_fraction

    tile = Image.new("RGB", (1400, 1400), "white")
    d = ImageDraw.Draw(tile)
    colour = CAD_COLOURS[name]
    d.rectangle([100, 1000, 700, 1300], outline=colour, width=2)  # a title-block frame
    d.line([(200, 400), (1200, 400)], fill=colour, width=4)
    try:
        font = ImageFont.truetype("Arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    d.text((300, 600), "33-PV-3010A", fill=colour, font=font)
    out = drop_marker_colour(tile).convert("L")
    assert out.getpixel((700, 400)) < 200  # the line stays visible
    assert out.crop((300, 600, 700, 660)).getextrema()[0] < 200  # so does the text
    assert ink_fraction(tile) > 0.0002  # the tile is not blank
