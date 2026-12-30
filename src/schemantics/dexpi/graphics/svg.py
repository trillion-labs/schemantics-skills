"""Render a sheet as SVG: the DEXPI file's own graphics, plus generated symbols for items that have none."""

from __future__ import annotations

import re

from html import escape

from ..geometry import Sheet, read_sheet
from ..xml import local, parse
from .symbols import SHEET_MM, place_symbol, primitives

W = 1000.0
ALIGN_X = {"Left": "start", "Center": "middle", "Right": "end"}
ALIGN_Y = {"Bottom": "auto", "Center": "central", "Top": "hanging"}


def _owner_map(root, sheet: dict) -> dict[str, str]:
    """DEXPI object id -> uid of the plant.yaml object a viewer should select."""
    out: dict[str, str] = {}
    if (sheet.get("sheet") or {}).get("source", {}).get("kind") != "dexpi":  # drawn by export_fresh
        from .fresh import fresh_object_ids

        out.update(fresh_object_ids(sheet))
    from ..ids import mint_dexpi_id

    for t in ("items", "lines", "connectors"):
        for o in sheet.get(t) or []:
            if o.get("dexpi_id"):
                out[o["dexpi_id"]] = o["uid"]
            elif t == "items" and o.get("class"):  # added in a change: the export mints its id the same way
                out[mint_dexpi_id(o["class"], o["uid"])] = o["uid"]
            for n in o.get("nozzles") or []:
                if n.get("dexpi_id"):
                    out[n["dexpi_id"]] = o["uid"]
    if root is not None:
        for obj in root.iter("Object"):
            oid = obj.get("id")
            if not oid or oid in out:
                continue
            p = obj.getparent()
            while p is not None:
                if p.tag == "Object" and p.get("id") in out:
                    out[oid] = out[p.get("id")]
                    break
                p = p.getparent()
    return out


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def render_svg(source: bytes | None, sheet: dict, only_new: bool = False) -> str:
    """Whole-sheet SVG. viewBox is 0 0 1000 H, H from the sheet's aspect ratio.

    source None (scan sheet): draws generated symbols only, for items added in plant changes
    (the scan image underneath shows the rest)."""
    root = parse(source) if source else None
    geo: Sheet | None = read_sheet(root) if root is not None else None
    mm = (geo.max_x - geo.min_x, geo.max_y - geo.min_y) if geo else SHEET_MM
    H = W * mm[1] / mm[0]
    k = W / mm[0]  # mm -> svg units
    owners = _owner_map(root, sheet)
    groups: dict[str | None, list[str]] = {}
    drawn: set[str] = set()

    def xy(x: float, y: float) -> tuple[float, float]:
        nx, ny = geo.normalize(x, y)
        return nx * W, ny * H

    if geo:
        for p in geo.primitives:
            uid = owners.get(p.owner) if p.owner else None
            if uid:
                drawn.add(uid)
            if p.kind == "polyline":
                pts = " ".join(f"{_fmt(a)},{_fmt(b)}" for a, b in (xy(*q) for q in p.points))
                tag = "polygon" if p.closed else "polyline"
                cls = "pipe" if p.extra.get("connector") else "ink"
                groups.setdefault(uid, []).append(f'<{tag} class="{cls}" points="{pts}"/>')
            elif p.kind == "text" and p.text.strip():
                x, y = xy(*p.points[0])
                align = p.extra.get("align", "CenterCenter")
                hx = next((v for key, v in ALIGN_X.items() if align.startswith(key)), "middle")
                vy = next((v for key, v in ALIGN_Y.items() if align.endswith(key)), "central")
                rot = (
                    f' transform="rotate({_fmt(p.rotation)} {_fmt(x)} {_fmt(y)})"' if p.rotation else ""
                )  # clockwise, as in DEXPI
                groups.setdefault(uid, []).append(
                    f'<text x="{_fmt(x)}" y="{_fmt(y)}" font-size="{_fmt(p.size * k)}" text-anchor="{hx}" '
                    f'dominant-baseline="{vy}"{rot}>{escape(p.text)}</text>'
                )

    if geo and (sheet.get("sheet") or {}).get("source", {}).get("kind") != "dexpi":
        _tag_labels(geo, owners, sheet, xy, groups)

    for item in sheet.get("items") or []:
        if item["uid"] in drawn or item["class"] == "ProcessSignalGeneratingFunction" and geo:
            continue
        if only_new or not geo:
            if (item.get("provenance") or {}).get("source") != "moc-edit":
                continue
        pl = place_symbol(
            item["class"],
            item["position"]["bbox"],
            item["kind"],
            item.get("location"),
            mm,
            item["position"].get("rotation", 0),
        )
        cx, cy = pl.cx * W, pl.cy * H
        parts = [f'<g transform="rotate({-pl.rotation} {_fmt(cx)} {_fmt(cy)})">'] if pl.rotation else []
        for prim in primitives(pl.symbol):
            if "polyline" in prim:
                pts = " ".join(
                    f"{_fmt(cx + x * pl.scale * k)},{_fmt(cy - y * pl.scale * k)}" for x, y in prim["polyline"]
                )
                parts.append(f'<polyline class="ink" points="{pts}"/>')
            elif "ellipse" in prim:
                ex, ey, rx, ry = prim["ellipse"]
                parts.append(
                    f'<ellipse class="ink" cx="{_fmt(cx + ex * pl.scale * k)}" cy="{_fmt(cy - ey * pl.scale * k)}" '
                    f'rx="{_fmt(rx * pl.scale * k)}" ry="{_fmt(ry * pl.scale * k)}"/>'
                )
        if pl.rotation:
            parts.append("</g>")
        if item.get("tag"):
            parts.append(
                f'<text x="{_fmt(cx)}" y="{_fmt((pl.cy - pl.h / 2) * H - 4)}" font-size="9" '
                f'text-anchor="middle">{escape(item["tag"])}</text>'
            )
        groups.setdefault(item["uid"], []).extend(parts)
        groups[item["uid"]].insert(0, "<!--generated-->")

    new = {i["uid"] for i in sheet.get("items") or [] if (i.get("provenance") or {}).get("source") == "moc-edit"}
    body = []
    for uid, parts in groups.items():
        if uid is None:
            body.append('<g class="static">' + "".join(parts) + "</g>")
        else:
            gen = ' data-generated="true"' if parts and parts[0] == "<!--generated-->" else ""
            gen += ' data-new="true"' if uid in new else ""
            body.append(
                f'<g data-uid="{escape(uid, quote=True)}"{gen}>'
                + "".join(p for p in parts if not p.startswith("<!--"))
                + "</g>"
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_fmt(W)} {_fmt(H)}" '
        f'data-sheet="{escape(sheet["sheet"]["uid"])}">{"".join(body)}</svg>'
    )


def kind_of(obj) -> str:
    return local(obj.get("type"))


LABEL_SIZE = 7.0


def tag_labels(geo: Sheet, owners: dict, sheet: dict, xy) -> list[dict]:
    """Where to put each tag on a sheet drawn by export_fresh (its symbols carry no text), in the units `xy` returns.
    Instrument bubbles show their letters and number inside, as on a P&ID (`part` letters / number); other tags go
    beside their symbol, in the first spot that touches no other label or symbol (below, above, right, left).
    Shared by the SVG and DXF writers."""
    items = {i["uid"]: i for i in sheet.get("items") or []}
    boxes: dict[str, list[float]] = {}
    for p in geo.primitives:
        uid = owners.get(p.owner) if p.owner else None
        if uid not in items or p.kind != "polyline" or p.extra.get("connector"):
            continue
        for q in p.points:
            x, y = xy(*q)
            b = boxes.setdefault(uid, [x, y, x, y])
            b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)
    taken = list(boxes.values())
    out: list[dict] = []

    def free(b) -> bool:
        return not any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in taken)

    for uid, b in boxes.items():
        tag = items[uid].get("tag")
        if not tag:
            continue
        cx, cy, w, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0], b[3] - b[1]
        m = re.match(r"^([A-Z]{1,5})-?(\S+)$", tag)
        if items[uid]["kind"] == "instrument" and m and w > 0:
            letters, number = m.groups()
            size = min(w * 0.9 / (max(len(letters), len(number)) * 0.6), h * 0.32)
            out.append({"uid": uid, "x": cx, "y": cy - h * 0.18, "size": size, "text": letters, "part": "letters"})
            out.append({"uid": uid, "x": cx, "y": cy + h * 0.2, "size": size, "text": number, "part": "number"})
            continue
        size = LABEL_SIZE
        tw, gap = len(tag) * size * 0.6, 2.0
        for x, y in (
            (cx, b[3] + gap + size / 2),
            (cx, b[1] - gap - size / 2),
            (b[2] + gap + tw / 2, cy),
            (b[0] - gap - tw / 2, cy),
        ):
            lb = [x - tw / 2, y - size / 2, x + tw / 2, y + size / 2]
            if free(lb):
                break
        taken.append(lb)
        out.append({"uid": uid, "x": x, "y": y, "size": size, "text": tag, "part": "tag"})
    return out


def _tag_labels(geo: Sheet, owners: dict, sheet: dict, xy, groups: dict) -> None:
    for lb in tag_labels(geo, owners, sheet, xy):
        groups.setdefault(lb["uid"], []).append(
            f'<text x="{_fmt(lb["x"])}" y="{_fmt(lb["y"])}" font-size="{_fmt(lb["size"])}" text-anchor="middle" '
            f'dominant-baseline="central">{escape(lb["text"])}</text>'
        )
