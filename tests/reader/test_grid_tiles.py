"""Tiles carry a labelled grid in page coordinates (0-1000), so positions can be read off exactly."""

import json

import pytest
from PIL import Image, ImageChops, ImageDraw

from schemantics_skills.cli import main
from schemantics_skills.reader.grid import GRID_UNITS, grid_marks, grid_step


@pytest.mark.parametrize("span", [20, 70, 140, 300, 700, 1000])
def test_a_tile_gets_five_to_ten_labels_per_axis(span):
    step = grid_step(span)
    assert 5 <= span // step + 1 <= 11


def test_marks_match_the_tile_bounds():
    width, height = 4000, 2800
    px = [1200, 600, 2600, 2000]  # 300..650 across, 214..714 down
    marks = grid_marks(px, width, height)
    xs = [m for m in marks if m["axis"] == "x"]
    ys = [m for m in marks if m["axis"] == "y"]
    assert xs and ys
    for m in xs:
        assert 300 <= m["value"] <= 650
        assert m["at"] == pytest.approx(m["value"] / GRID_UNITS * width - px[0], abs=1)
    for m in ys:
        assert 1000 * 600 / 2800 <= m["value"] <= 1000 * 2000 / 2800
        assert m["at"] == pytest.approx(m["value"] / GRID_UNITS * height - px[1], abs=1)


def drawing(path):
    img = Image.new("RGB", (3300, 2300), "white")
    d = ImageDraw.Draw(img)
    for y in range(100, 2300, 120):
        d.line([(50, y), (3250, y)], fill="black", width=4)
        for x in range(100, 3200, 400):
            d.ellipse([x, y - 30, x + 60, y + 30], outline="black", width=4)
            d.text((x + 5, y - 10), "FT-101", fill="black", font_size=18)
    img.save(path, resolution=200)


def test_render_draws_the_grid_on_tiles_but_not_on_the_page(tmp_path):
    pdf, work = tmp_path / "d.pdf", tmp_path / "work"
    drawing(pdf)
    assert main(["read", "probe", str(pdf), "--work", str(work)]) == 0
    assert main(["read", "render", str(work), "--no-auto-rotate", "--long-edge", "3300"]) == 0
    page_dir = work / "pages" / "page_01"
    meta = json.loads((page_dir / "tiles.json").read_text())
    page = Image.open(page_dir / "page.png").convert("RGB")
    t = meta["tiles"][0]
    tile = Image.open(page_dir / "tiles" / f"{t['name']}.png").convert("RGB")
    assert ImageChops.difference(tile, page.crop(tuple(t["px"]))).getbbox() is not None  # grid drawn on the tile
    assert meta["grid"]["units"] == GRID_UNITS and meta["grid"]["step"] > 0


def test_no_grid_option_keeps_plain_tiles(tmp_path):
    pdf, work = tmp_path / "d.pdf", tmp_path / "work"
    drawing(pdf)
    main(["read", "probe", str(pdf), "--work", str(work)])
    assert main(["read", "render", str(work), "--no-auto-rotate", "--long-edge", "3300", "--no-grid"]) == 0
    page_dir = work / "pages" / "page_01"
    meta = json.loads((page_dir / "tiles.json").read_text())
    page = Image.open(page_dir / "page.png").convert("RGB")
    t = meta["tiles"][0]
    tile = Image.open(page_dir / "tiles" / f"{t['name']}.png").convert("RGB")
    assert ImageChops.difference(tile, page.crop(tuple(t["px"]))).getbbox() is None


def test_text_hints_read_the_clean_page_not_the_gridded_tiles(tmp_path):
    pdf, work = tmp_path / "d.pdf", tmp_path / "work"
    drawing(pdf)
    main(["read", "probe", str(pdf), "--work", str(work)])
    assert main(["read", "render", str(work), "--no-auto-rotate", "--long-edge", "3300"]) == 0
    for tile in (work / "pages" / "page_01" / "tiles").glob("*.png"):
        tile.unlink()  # hints must not need them
    assert main(["read", "hints", str(work)]) == 0


def test_crop_has_the_grid_too(tmp_path):
    pdf, work = tmp_path / "d.pdf", tmp_path / "work"
    drawing(pdf)
    main(["read", "probe", str(pdf), "--work", str(work)])
    main(["read", "render", str(work), "--no-auto-rotate", "--long-edge", "3300"])
    out = tmp_path / "c.png"
    assert (
        main(["read", "crop", str(work), "--page", "1", "--bbox", "0.2", "0.2", "0.4", "0.4", "--out", str(out)]) == 0
    )
    plain = tmp_path / "p.png"
    main(
        [
            "read",
            "crop",
            str(work),
            "--page",
            "1",
            "--bbox",
            "0.2",
            "0.2",
            "0.4",
            "0.4",
            "--out",
            str(plain),
            "--no-grid",
        ]
    )
    assert ImageChops.difference(Image.open(out).convert("RGB"), Image.open(plain).convert("RGB")).getbbox() is not None
