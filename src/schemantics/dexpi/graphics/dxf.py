"""Write a sheet as an editable DXF drawing (mm, y up), with what an engineer should check marked on it.

Layers: one per kind (EQUIPMENT, PIPING, INSTRUMENTS, SIGNALS, LABELS, DRAWING), prefixed with the item's marked
subsystem (`SS-01_FEED-EQUIPMENT`) when it has one. Tags are TEXT/MTEXT, never outlines. CHECK-UNSURE clouds go round
items read with low confidence and not yet confirmed; CHECK-NOT-REDRAWN clouds go over areas marked unreadable.
The scan can go underneath on layer SCAN, switched off."""

from __future__ import annotations

import re
from pathlib import Path

import ezdxf

from ..geometry import read_sheet
from ..xml import parse
from .svg import W, _owner_map, tag_labels

UNSURE_BELOW = 0.8  # provenance.confidence under this, and not confirmed: worth a look
KIND_LAYER = {"equipment": "EQUIPMENT", "piping_component": "PIPING", "instrument": "INSTRUMENTS"}
ACI = {"red": 1, "yellow": 2, "green": 3, "blue": 5, "pink": 6, "purple": 200, "orange": 30}
GRID_COLS, GRID_ROWS = 8, 6
CHECK_COLOUR = 1  # red
FIELDS = ["number", "layer", "item", "kind", "grid", "why", "note"]


def _layer_safe(name: str) -> str:
    return re.sub(r'[<>/\\":;?*|=`,]', "", name.strip().upper().replace(" ", "_")) or "SUBSYSTEM"


def grid_square(nx: float, ny: float) -> str:
    """Drawing-border style grid reference for a normalized point: rows A.. top to bottom, columns 1.. left to right."""
    row = min(GRID_ROWS - 1, max(0, int(ny * GRID_ROWS)))
    col = min(GRID_COLS - 1, max(0, int(nx * GRID_COLS)))
    return f"{chr(65 + row)}{col + 1}"


def _cloud(x0: float, y0: float, x1: float, y1: float, arc: float = 4.0) -> list[tuple[float, float, float]]:
    """Revision cloud round a box: points clockwise (y up), each short side bowing out (bulge -0.5)."""
    pts: list[tuple[float, float, float]] = []
    corners = [(x0, y1), (x1, y1), (x1, y0), (x0, y0)]
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1]):
        n = max(2, round(max(abs(bx - ax), abs(by - ay)) / arc))
        pts += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n, -0.5) for k in range(n)]
    return pts


def to_dxf(sheet: dict, xml: bytes, scan_image: Path | None = None) -> tuple[ezdxf.document.Drawing, list[dict]]:
    """DXF document for one exported sheet (`xml` = its DEXPI export), and the check list rows numbered on it."""
    root = parse(xml)
    geo = read_sheet(root)
    wmm, hmm = geo.max_x - geo.min_x, geo.max_y - geo.min_y
    H = W * hmm / wmm
    k = W / wmm
    owners = _owner_map(root, sheet)
    items = {i["uid"]: i for i in sheet.get("items") or []}
    kind = {i["uid"]: KIND_LAYER.get(i["kind"], "EQUIPMENT") for i in items.values()}
    kind |= {ln["uid"]: "PIPING" for ln in sheet.get("lines") or []}
    kind |= {c["uid"]: "PIPING" for c in sheet.get("connectors") or []}
    kind |= {s["uid"]: "SIGNALS" for s in sheet.get("signals") or []}

    doc = ezdxf.new("R2013", setup=True)
    doc.units = ezdxf.units.MM
    doc.header["$INSUNITS"] = ezdxf.units.MM
    doc.styles.add("SCHEMANTICS", font="arial.ttf")
    msp = doc.modelspace()

    def layer(name: str, colour: int = 7) -> str:
        if name not in doc.layers:
            doc.layers.add(name, color=colour)
        return name

    def prefix(uid: str | None) -> tuple[str, int]:
        sub = (items.get(uid) or {}).get("subsystem") if uid else None
        if not sub:
            return "", 7
        return _layer_safe(sub.get("label") or sub["colour"]) + "-", ACI.get(sub["colour"], 7)

    def on(uid: str | None, what: str) -> str:
        pre, colour = prefix(uid)
        return layer(pre + what, colour)

    def mm(x: float, y: float) -> tuple[float, float]:  # DEXPI mm, y down -> DXF mm, y up
        return x - geo.min_x, geo.max_y - y

    def svg_mm(x: float, y: float) -> tuple[float, float]:  # svg units (labels) -> DXF mm
        return x / k, (H - y) / k

    if scan_image is not None:
        from PIL import Image

        with Image.open(scan_image) as im:
            px = im.size
        doc.layers.add("SCAN", color=8).off()
        image_def = doc.add_image_def(filename=Path(scan_image).name, size_in_pixel=px)
        msp.add_image(image_def, insert=(0, 0), size_in_units=(wmm, hmm), dxfattribs={"layer": "SCAN"})

    for p in geo.primitives:
        uid = owners.get(p.owner) if p.owner else None
        if p.kind == "polyline" and len(p.points) >= 2:
            what = kind.get(uid, "DRAWING") if uid else "DRAWING"
            msp.add_lwpolyline([mm(*q) for q in p.points], close=p.closed, dxfattribs={"layer": on(uid, what)})
        elif p.kind == "text" and p.text.strip():
            align = p.extra.get("align", "CenterCenter")
            v = next((n for n, key in ((1, "Top"), (2, "Center"), (3, "Bottom")) if align.endswith(key)), 2)
            h = next((n for n, key in ((1, "Left"), (2, "Center"), (3, "Right")) if align.startswith(key)), 2)
            msp.add_mtext(
                p.text,
                dxfattribs={
                    "layer": on(uid, "LABELS"),
                    "insert": mm(*p.points[0]),
                    "char_height": p.size,
                    "attachment_point": (v - 1) * 3 + h,
                    "rotation": -p.rotation,
                    "style": "SCHEMANTICS",
                },
            )

    if (sheet.get("sheet") or {}).get("source", {}).get("kind") != "dexpi":
        labels = tag_labels(geo, owners, sheet, lambda x, y: ((x - geo.min_x) * k, (y - geo.min_y) * k))
        bubbles: dict[str, list[dict]] = {}
        for lb in labels:
            if lb["part"] == "tag":
                _mtext(msp, lb["text"], svg_mm(lb["x"], lb["y"]), lb["size"] / k, on(lb["uid"], "LABELS"))
            else:
                bubbles.setdefault(lb["uid"], []).append(lb)
        for uid, parts in bubbles.items():  # one entity per instrument tag, letters over number
            letters, number = sorted(parts, key=lambda lb: lb["y"])
            mid = svg_mm(letters["x"], (letters["y"] + number["y"]) / 2)
            height = letters["size"] / k * 0.85
            spacing = (number["y"] - letters["y"]) / k / (height * 5 / 3)  # baselines as far apart as in the SVG
            _mtext(msp, f"{letters['text']}\\P{number['text']}", mid, height, on(uid, "LABELS"), spacing)

    rows = _check_marks(sheet, msp, layer, wmm, hmm)
    return doc, rows


def _mtext(msp, text: str, at: tuple[float, float], height: float, layer: str, spacing: float = 1.0) -> None:
    attribs = {"layer": layer, "insert": at, "char_height": height, "attachment_point": 5, "style": "SCHEMANTICS"}
    if spacing != 1.0:
        attribs |= {"line_spacing_factor": max(0.25, min(4.0, spacing)), "line_spacing_style": 2}
    msp.add_mtext(text, dxfattribs=attribs)


def _check_marks(sheet: dict, msp, layer, wmm: float, hmm: float) -> list[dict]:
    """Numbered clouds for what to check, and the matching check list rows."""
    todo = []
    for i in sheet.get("items") or []:
        prov = i.get("provenance") or {}
        conf = prov.get("confidence")
        bbox = (i.get("position") or {}).get("bbox")
        if bbox and conf is not None and conf < UNSURE_BELOW and prov.get("review") != "confirmed":
            todo.append(
                (
                    "CHECK-UNSURE",
                    bbox,
                    i.get("tag") or i.get("name") or i["class"],
                    i["kind"],
                    f"read with low confidence ({conf:.2f})",
                    prov.get("notes") or i.get("notes") or "",
                )
            )
    todo.sort(key=lambda t: (t[1][1], t[1][0]))
    for a in sheet.get("review_areas") or []:
        if a["state"] == "unreadable":
            todo.append(("CHECK-NOT-REDRAWN", a["bbox"], "", "area", "marked unreadable", a.get("note") or ""))

    rows = []
    for n, (lay, b, name, kind, why, note) in enumerate(todo, start=1):
        layer(lay, 1)
        pad = 2.0
        x0, x1 = b[0] * wmm - pad, b[2] * wmm + pad
        y0, y1 = (1 - b[3]) * hmm - pad, (1 - b[1]) * hmm + pad
        msp.add_lwpolyline(_cloud(x0, y0, x1, y1), format="xyb", close=True, dxfattribs={"layer": lay})
        _mtext(msp, str(n), (x0 - 2.5, y1 + 2.5), 3.0, lay)
        grid = grid_square((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        rows.append({"number": n, "layer": lay, "item": name, "kind": kind, "grid": grid, "why": why, "note": note})
    return rows
