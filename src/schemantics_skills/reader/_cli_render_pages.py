# Adapted from pid-to-kg (MIT, (c) 2026 The pid-to-kg contributors, commit 97e27f66ec3a).
# Now maintained as part of schemantics-skills; see NOTICE.
#!/usr/bin/env python3
"""Render P&ID pages into an overview plus overlapping tiles for visual reading.

For every page this writes, under <work>/pages/page_NN/:

    page.png           full-resolution render (used by crop.py)
    overview.png       whole sheet, long edge 1568 px
    overview_grid.png  the overview with the tile grid and tile names drawn on
    tiles/rRcC.png     overlapping tiles (default 1400 px, 200 px overlap)
    tiles.json         tile positions in pixels and normalized page coordinates
    tiles/             the tiles, each with a labelled grid in page coordinates 0-1000 (--no-grid: without)
    markups.json       coloured areas marked on the print, and markup drawn in a PDF viewer (annotations)

Vector pages are rendered from their vectors; raster pages at the scan's
native resolution, upscaled (at most 2.5x, long edge up to 16000 px) and contrast-enhanced. When OCR is
available it detects the page orientation (--rotation overrides it) and
measures the text size (on full-resolution crops for scans, since a preview
only sees the larger text), and the resolution is chosen so small text is
comfortably legible in each tile (--long-edge overrides it). Pages whose
text is small even on the scan are reported. Tiles with
almost no ink are marked blank and need not be read.

Usage:
    python render_pages.py work/my-plant [--pages 1-3,5] [--rotation 90]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


from schemantics_skills.reader import ocr  # noqa: E402
from schemantics_skills.reader.grid import GRID_UNITS, grid_step  # noqa: E402
from schemantics_skills.reader.grid import draw_grid as draw_page_grid  # noqa: E402
from schemantics_skills.reader.markups import find_annotation_marks, find_marker_areas  # noqa: E402
from schemantics_skills.reader.pdf import ink_fraction, render_page, tile_grid  # noqa: E402

OVERVIEW_LONG_EDGE = 1568
BLANK_INK = 0.0002  # a lone instrument bubble is ~0.0003 of a tile
PREVIEW_EDGE = 2400
# Render so that small text (25th percentile OCR box) is about this tall in a
# tile. Claude downsamples a 1400 px tile to ~1090 px, leaving ~16 px text.
TARGET_TEXT_BOX = 32
MIN_EDGE, MAX_EDGE = 3000, 8000
# Scans with small text (several drawings on one page) may be zoomed further.
RASTER_MAX_EDGE = 16000
# OCR box height on the scan itself below which text is hard to read even zoomed in.
SMALL_TEXT_PX = 20
DEFAULT_VECTOR_EDGE, DEFAULT_RASTER_EDGE = 5000, 4000


def parse_pages(spec: str | None, n: int, default: list[int] | None = None) -> list[int]:
    """Parse '1-3,5'. With no spec, use `default` (the pages chosen at probe time) or all pages."""
    if not spec:
        return [p for p in default if 1 <= p <= n] if default else list(range(1, n + 1))
    out: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return [p for p in out if 1 <= p <= n]


def _cores(tiles, key_lo, key_hi, total):
    """Split the overlap between neighbouring tiles at its midpoint."""
    spans = sorted({(t["px"][key_lo], t["px"][key_hi]) for t in tiles})
    cores = {}
    for i, (lo, hi) in enumerate(spans):
        c_lo = 0 if i == 0 else (spans[i - 1][1] + lo) / 2
        c_hi = total if i == len(spans) - 1 else (hi + spans[i + 1][0]) / 2
        cores[i + 1] = (c_lo, c_hi)
    return cores


def draw_grid(overview, tiles, scale, width, height):
    """Overlay each tile's core region (overlaps split at the midpoint) and its name."""
    from PIL import ImageDraw, ImageFont

    img = overview.convert("RGB")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    xs = _cores(tiles, 0, 2, width)
    ys = _cores(tiles, 1, 3, height)
    for t in tiles:
        x0, x1 = xs[t["col"]]
        y0, y1 = ys[t["row"]]
        x0, y0, x1, y1 = (round(v * scale) for v in (x0, y0, x1, y1))
        colour = (170, 170, 170) if t.get("blank") else (220, 30, 30)
        d.rectangle([x0, y0, x1, y1], outline=colour, width=1)
        d.text((x0 + 5, y0 + 3), t["name"], fill=colour, font=font)
    return img


def native_long_edge(info: dict) -> float | None:
    """Long edge in pixels of a raster page at the scan's own resolution."""
    dpi = info.get("effective_image_dpi")
    return dpi * max(info["width_pt"], info["height_pt"]) / 72 if dpi else None


def measure_on_scan(pdf, page_no, cls, rotation, auto_rotate):
    """Text size and orientation from full-resolution crops, for text too small for the preview.

    Returns (rotation or None, text box height as a fraction of the long edge, or None).
    """
    rots = (0, 90, 180, 270) if auto_rotate else (rotation or 0,)
    img = render_page(pdf, page_no, cls, 0, raster_long_edge=0)
    tiles = tile_grid(img.width, img.height)
    for t in tiles:
        t["ink"] = ink_fraction(img.crop(tuple(t["px"])))
    scores, heights = {r: 0.0 for r in rots}, []
    for t in sorted(tiles, key=lambda t: -t["ink"])[:3]:
        _, sc, _ = ocr.detect_rotation(img.crop(tuple(t["px"])), rotations=rots)
        for r in rots:
            scores[r] += sc[r]
    best = max(scores, key=scores.get)
    if not scores[best]:
        return None, None
    for t in sorted(tiles, key=lambda t: -t["ink"])[:3]:
        _, _, h = ocr.detect_rotation(img.crop(tuple(t["px"])), rotations=(best,))
        if h:
            heights.append(h)
    box = sorted(heights)[len(heights) // 2] / max(img.size) if heights else None
    return best, box


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", type=Path)
    ap.add_argument("--pages", help="pages to render, e.g. '1-3,5' (default: the pages chosen at probe time)")
    ap.add_argument(
        "--rotation",
        type=int,
        choices=(0, 90, 180, 270),
        help="clockwise rotation for the selected pages (overrides detection)",
    )
    ap.add_argument("--no-auto-rotate", action="store_true", help="skip OCR orientation detection")
    ap.add_argument(
        "--long-edge",
        type=int,
        help="render long edge in px (default: chosen from measured text size; "
        f"{DEFAULT_VECTOR_EDGE} for vector pages without OCR)",
    )
    ap.add_argument("--no-grid", action="store_true", help="tiles without the labelled page-coordinate grid")
    ap.add_argument("--tile", type=int, default=1400)
    ap.add_argument("--overlap", type=int, default=200)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    from PIL import Image

    manifest_path = args.work / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pdf = manifest["source_pdf"]
    pages = parse_pages(args.pages, len(manifest["pages"]), manifest.get("selected_pages"))
    can_ocr = ocr.available()
    if not can_ocr and not args.no_auto_rotate and args.rotation is None:
        print(f"note: {ocr.maybe_import_error()}")

    for page_no in pages:
        info = manifest["pages"][page_no - 1]
        cls = info["page_class"]
        if cls == "blank":
            print(f"page {page_no}: blank, skipped")
            continue
        rotation = info.get("rotation")
        text_box = None
        if args.rotation is not None:
            rotation, info["rotation_source"] = args.rotation, "user"
        if can_ocr and (rotation is None and not args.no_auto_rotate or args.long_edge is None):
            preview = render_page(pdf, page_no, cls, 0, vector_long_edge=PREVIEW_EDGE, raster_long_edge=PREVIEW_EDGE)
            auto = rotation is None and not args.no_auto_rotate
            if auto:
                rotation, scores, text_box = ocr.detect_rotation(preview)
                info["rotation_source"], info["rotation_scores"] = "ocr", scores
            else:
                _, _, text_box = ocr.detect_rotation(preview, rotations=(rotation or 0,))
            if text_box:
                # Text box height at the long edge the render will use.
                text_box = text_box / max(preview.size)
            if cls.startswith("raster"):
                # A preview only sees the larger text on a scan; measure the small text on
                # the scan itself. If the preview read nothing, its orientation guess is
                # noise too, so find that again as well.
                redo = auto and not text_box
                found, scan_box = measure_on_scan(pdf, page_no, cls, None if redo else rotation, redo)
                if redo and found is not None:
                    rotation = found
                    info["rotation_source"] = "ocr (full resolution)"
                text_box = scan_box or text_box
        if rotation is None:
            rotation, info["rotation_source"] = 0, "default (unverified)"
        info["rotation"] = rotation

        long_edge = args.long_edge
        if long_edge is None and text_box:
            long_edge = round(TARGET_TEXT_BOX / text_box)
            lo, hi = (MIN_EDGE, RASTER_MAX_EDGE if cls.startswith("raster") else MAX_EDGE)
            long_edge = max(lo, min(hi, long_edge))
            info["text_box_fraction"] = round(text_box, 5)
            scan_edge = native_long_edge(info) if cls.startswith("raster") else None
            if scan_edge:
                info["text_height_px"] = round(text_box * scan_edge, 1)
                info["small_text"] = info["text_height_px"] < SMALL_TEXT_PX
        img = render_page(
            pdf,
            page_no,
            cls,
            rotation,
            vector_long_edge=long_edge or DEFAULT_VECTOR_EDGE,
            raster_long_edge=long_edge or DEFAULT_RASTER_EDGE,
        )
        out = args.work / "pages" / f"page_{page_no:02d}"
        (out / "tiles").mkdir(parents=True, exist_ok=True)
        for old in (out / "tiles").glob("*.png"):
            old.unlink()
        img.save(out / "page.png")

        tiles = tile_grid(img.width, img.height, args.tile, args.overlap)
        for t in tiles:
            crop = img.crop(tuple(t["px"]))
            t["ink"] = round(ink_fraction(crop), 5)
            t["blank"] = t["ink"] < BLANK_INK
            if not args.no_grid:  # after the blank check: the grid is not ink
                crop = draw_page_grid(crop, t["px"], img.width, img.height)
            crop.save(out / "tiles" / f"{t['name']}.png")

        scale = OVERVIEW_LONG_EDGE / max(img.size)
        overview = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        overview.save(out / "overview.png")
        draw_grid(overview, tiles, scale, img.width, img.height).save(out / "overview_grid.png")

        meta = {
            "page": page_no,
            "page_class": cls,
            "rotation": rotation,
            "rotation_source": info.get("rotation_source"),
            "width": img.width,
            "height": img.height,
            "tile": args.tile,
            "grid": None
            if args.no_grid
            else {"units": GRID_UNITS, "step": grid_step(args.tile / max(img.size) * GRID_UNITS)},
            "overlap": args.overlap,
            "tiles": tiles,
        }
        (out / "tiles.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        # Coloured areas drawn on the print (e.g. commissioning subsystems); Claude fills in their labels.
        markups = out / "markups.json"
        areas = find_marker_areas(img) + find_annotation_marks(pdf, page_no, rotation or 0)
        if areas:
            markups.write_text(json.dumps({"page": page_no, "areas": areas}, indent=2), encoding="utf-8")
        elif markups.exists():
            markups.unlink()
        info["rendered"] = {
            "width": img.width,
            "height": img.height,
            "tiles": len(tiles),
            "non_blank_tiles": sum(not t["blank"] for t in tiles),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if info.get("small_text"):
            print(
                f"page {page_no}: small text (about {info['text_height_px']:.0f} px on the scan); "
                "zoomed in, but read slowly and mark unsure tags low confidence"
            )
        print(
            f"page {page_no}: {cls}, rotation {rotation} ({info.get('rotation_source')}), "
            f"{img.width}x{img.height}, {info['rendered']['non_blank_tiles']}/{len(tiles)} "
            f"non-blank tiles -> {out}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
