"""Text for a sheet drawn from a scan: tags, line numbers, valve sizes and off-page connectors.

Placed once, in DEXPI sheet millimetres (y down), and written into the DEXPI graphics by export_fresh, so every tool
that opens the file shows them and the SVG and DXF writers draw them from there. Each label goes in the first spot
that touches no symbol and no label already placed."""

from __future__ import annotations

import re

from ..geometry import Sheet

TAG_MM = 2.9  # beside-symbol tags
SMALL_MM = 2.2  # line numbers, valve sizes, connector text
GAP_MM = 0.8


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _box(x: float, y: float, text: str, size: float, rotation: float = 0.0) -> list[float]:
    w, h = len(text) * size * 0.6, size
    if rotation % 180:
        w, h = h, w
    return [x - w / 2, y - h / 2, x + w / 2, y + h / 2]


def plan_labels(geo: Sheet, owners: dict[str, str], sheet: dict) -> list[dict]:
    """Every label to draw: {uid, x, y, size, rotation, text, part, box?}. `owners` maps DEXPI ids to plant uids.
    rotation is in degrees, clockwise as in DEXPI. `box` (connectors) is a rectangle to draw round the text."""
    items = {i["uid"]: i for i in sheet.get("items") or []}
    lines = {ln["uid"]: ln for ln in sheet.get("lines") or []}
    symbol: dict[str, list[float]] = {}
    pipes: dict[str, list[tuple[float, float]]] = {}
    for p in geo.primitives:
        uid = owners.get(p.owner) if p.owner else None
        if p.kind != "polyline" or uid is None:
            continue
        if p.extra.get("connector"):
            if uid in lines and len(p.points) > len(pipes.get(uid, [])):
                pipes[uid] = list(p.points)
            continue
        if uid in items:
            for x, y in p.points:
                b = symbol.setdefault(uid, [x, y, x, y])
                b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)
    taken = list(symbol.values())
    out: list[dict] = []

    def place(uid, text, size, spots, part, rotation=0.0) -> None:
        spots = list(spots)
        for x, y, *rot in spots:
            r = rot[0] if rot else rotation
            b = _box(x, y, text, size, r)
            if not any(_overlaps(b, o) for o in taken):
                break
        else:
            x, y, *rot = spots[0]
            r = rot[0] if rot else rotation
            b = _box(x, y, text, size, r)
        taken.append(b)
        out.append({"uid": uid, "x": x, "y": y, "size": size, "rotation": r, "text": text, "part": part})

    def around(b, text, size):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        tw = len(text) * size * 0.6
        steps = [0, -1, 1, -2, 2]
        below = [(cx + s * tw * 0.6, b[3] + GAP_MM + size / 2) for s in steps]
        above = [(cx + s * tw * 0.6, b[1] - GAP_MM - size / 2) for s in steps]
        side = [(b[2] + GAP_MM + tw / 2, cy), (b[0] - GAP_MM - tw / 2, cy)]
        lower = [(cx, b[3] + GAP_MM + size * (1.5 + k)) for k in range(4)]
        return below[:1] + above[:1] + side + below[1:] + above[1:] + lower

    # tags: instrument letters and number inside the bubble, other tags beside the symbol
    for uid, b in symbol.items():
        tag = items[uid].get("tag")
        if not tag:
            continue
        cx, cy, w, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0], b[3] - b[1]
        m = re.match(r"^([A-Z]{1,5})[- ]?(\S+)$", tag)
        if items[uid]["kind"] == "instrument" and m and w > 0:
            letters, number = m.groups()
            size = min(w * 0.9 / (max(len(letters), len(number)) * 0.6), h * 0.32)
            out.append(
                {
                    "uid": uid,
                    "x": cx,
                    "y": cy - h * 0.18,
                    "size": size,
                    "rotation": 0.0,
                    "text": letters,
                    "part": "letters",
                }
            )
            out.append(
                {
                    "uid": uid,
                    "x": cx,
                    "y": cy + h * 0.2,
                    "size": size,
                    "rotation": 0.0,
                    "text": number,
                    "part": "number",
                }
            )
            continue
        place(uid, tag, TAG_MM, around(b, tag, TAG_MM), "tag")

    # untagged valves and fittings: size and printed name
    for uid, b in symbol.items():
        it = items[uid]
        if it["kind"] != "piping_component" or it.get("tag"):
            continue
        text = " ".join(v for v in (it.get("size"), it.get("name")) if v)
        if text:
            place(uid, text, SMALL_MM, around(b, text, SMALL_MM), "valve_spec")

    # line numbers along the longest straight run of each pipe
    for uid, pts in pipes.items():
        number = lines[uid].get("line_number")
        if not number or len(pts) < 2:
            continue
        segs = sorted(zip(pts, pts[1:]), key=lambda s: -((s[1][0] - s[0][0]) ** 2 + (s[1][1] - s[0][1]) ** 2))
        spots = []
        for (x0, y0), (x1, y1) in segs[:3]:
            for t in (0.5, 0.3, 0.7):
                x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                off = GAP_MM / 2 + SMALL_MM / 2
                if abs(x1 - x0) >= abs(y1 - y0):
                    spots += [(x, y - off, 0.0), (x, y + off, 0.0)]
                else:  # vertical run: read from the bottom up
                    spots += [(x - off, y, 270.0), (x + off, y, 270.0)]
        place(uid, number, SMALL_MM, spots, "line_number")

    # off-page connectors: a box with the other sheet's number, the name beside it
    ends = {ln[e]["connector"]: uid for uid, ln in lines.items() for e in ("from", "to") if ln[e].get("connector")}
    for c in sheet.get("connectors") or []:
        bbox = (c.get("position") or {}).get("bbox")
        uid = ends.get(c["uid"])
        if not bbox or uid is None:
            continue
        x0, y0 = bbox[0] * (geo.max_x - geo.min_x) + geo.min_x, bbox[1] * (geo.max_y - geo.min_y) + geo.min_y
        x1, y1 = bbox[2] * (geo.max_x - geo.min_x) + geo.min_x, bbox[3] * (geo.max_y - geo.min_y) + geo.min_y
        other = c.get("other_sheet") or ""
        size = min(SMALL_MM, (x1 - x0) * 0.9 / (max(len(other), 1) * 0.6))
        out.append(
            {
                "uid": uid,
                "x": (x0 + x1) / 2,
                "y": (y0 + y1) / 2,
                "size": size,
                "rotation": 0.0,
                "text": other,
                "part": "connector",
                "box": [x0, y0, x1, y1],
            }
        )
        taken.append([x0, y0, x1, y1])
        if c.get("name"):
            place(uid, c["name"], SMALL_MM, around([x0, y0, x1, y1], c["name"], SMALL_MM), "connector_name")
    return out
