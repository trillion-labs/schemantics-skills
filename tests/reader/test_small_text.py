"""Sheets with very small text (several drawings on one page) must be rendered large enough to read."""

import json

import pytest
from PIL import Image, ImageDraw, ImageFont

from schemantics_skills.cli import main
from schemantics_skills.reader import ocr

pytestmark = pytest.mark.skipif(not ocr.available(), reason="OCR extra not installed")


def small_text_scan(path, size=(6000, 4000), font_px=9):
    """A clean scan whose tags are too small to see in a 2400 px preview."""
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("Arial.ttf", font_px)
    except OSError:
        font = ImageFont.load_default(size=font_px)
    n = 0
    for y in range(300, size[1] - 300, 220):
        d.line([(200, y + 40), (size[0] - 200, y + 40)], fill="black", width=2)
        for x in range(300, size[0] - 400, 420):
            n += 1
            d.text((x, y), f"FT-{1000 + n}", fill="black", font=font)
    img.save(path, resolution=300)


def render(tmp_path, capsys):
    pdf, work = tmp_path / "montage.pdf", tmp_path / "work"
    small_text_scan(pdf)
    assert main(["read", "probe", str(pdf), "--work", str(work)]) == 0
    assert main(["read", "render", str(work)]) == 0
    manifest = json.loads((work / "manifest.json").read_text())
    return manifest["pages"][0], capsys.readouterr().out


def test_small_text_scan_is_rendered_larger(tmp_path, capsys):
    page, _ = render(tmp_path, capsys)
    assert page["rendered"]["width"] >= 6000 * 1.5  # zoomed in, not left at the scan's own size
    assert page["text_height_px"] < 24  # measured on the scan itself, not on the preview


def test_small_text_is_reported(tmp_path, capsys):
    page, out = render(tmp_path, capsys)
    assert page["small_text"] is True
    assert "small text" in out


def test_ordinary_text_is_not_flagged(tmp_path, capsys):
    pdf, work = tmp_path / "plain.pdf", tmp_path / "work"
    small_text_scan(pdf, size=(3000, 2000), font_px=40)
    assert main(["read", "probe", str(pdf), "--work", str(work)]) == 0
    assert main(["read", "render", str(work)]) == 0
    page = json.loads((work / "manifest.json").read_text())["pages"][0]
    assert page["small_text"] is False
    assert "small text" not in capsys.readouterr().out
