"""A labelled grid on tiles and crops, in page coordinates (0-1000 across and down), so a position can be read off
the image instead of estimated. Only what Claude looks at gets it: page.png, the blank check and text hints stay clean.
"""

from __future__ import annotations

GRID_UNITS = 1000  # page coordinates on the grid: 0..1000 across and down (bbox = value / 1000)
STEPS = (1, 2, 5, 10, 20, 25, 50, 100, 200)
COLOUR = (35, 88, 212)  # blue: not a drawing colour on most sheets
TICK = 14


def grid_step(span: float) -> int:
    """Smallest round step that puts at most ten intervals across `span` page units."""
    return next((s for s in STEPS if span / s <= 10), STEPS[-1])


def grid_marks(px: list[int], width: int, height: int) -> list[dict]:
    """Grid lines crossing a region of the page: {axis: x|y, value: page units, at: pixels from the region's edge}."""
    x0, y0, x1, y1 = px
    span = max((x1 - x0) / width, (y1 - y0) / height) * GRID_UNITS
    step = grid_step(span)
    out = []
    for axis, lo, hi, size in (("x", x0, x1, width), ("y", y0, y1, height)):
        a, b = lo / size * GRID_UNITS, hi / size * GRID_UNITS
        v = -(-a // step) * step
        while v <= b:
            out.append({"axis": axis, "value": int(v), "at": round(v / GRID_UNITS * size - lo, 1)})
            v += step
    return out


def draw_grid(img, px: list[int], width: int, height: int, scale: float = 1.0):
    """A copy of `img` (the region `px` of a width x height page, resized by `scale`) with ticks and labels on its
    edges and faint dotted lines across."""
    from PIL import ImageDraw, ImageFont

    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    font = ImageFont.load_default(size=max(14, round(min(out.size) / 60)))
    for m in grid_marks(px, width, height):
        at = m["at"] * scale
        label = str(m["value"])
        if m["axis"] == "x":
            for y in range(0, out.height, 12):
                d.point((at, y), fill=COLOUR)
            d.line([(at, 0), (at, TICK)], fill=COLOUR, width=2)
            d.line([(at, out.height - TICK), (at, out.height)], fill=COLOUR, width=2)
            xy = (at + 3, TICK)
        else:
            if at < TICK + font.size * 1.5:  # would sit on the labels across the top
                continue
            for x in range(0, out.width, 12):
                d.point((x, at), fill=COLOUR)
            d.line([(0, at), (TICK, at)], fill=COLOUR, width=2)
            d.line([(out.width - TICK, at), (out.width, at)], fill=COLOUR, width=2)
            xy = (TICK + 3, at + 2)
        d.rectangle(d.textbbox(xy, label, font=font), fill="white")
        d.text(xy, label, fill=COLOUR, font=font)
    return out
