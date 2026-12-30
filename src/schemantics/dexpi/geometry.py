"""DEXPI diagram geometry: every drawn primitive in sheet coordinates, with the plant object it represents."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .xml import components, data_float, data_points, data_str, index_ids, local, refs


@dataclass
class Primitive:
    kind: str  # polyline | ellipse | text
    points: list[tuple[float, float]]  # polyline points, or ellipse/text anchor
    owner: str | None  # id of the plant object represented
    rx: float = 0.0
    ry: float = 0.0
    rotation: float = 0.0
    text: str = ""
    size: float = 0.0
    closed: bool = False
    extra: dict = field(default_factory=dict)


@dataclass
class Sheet:
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    primitives: list[Primitive]

    def normalize(self, x: float, y: float) -> tuple[float, float]:
        """DEXPI 2.0 y points down, as does normalized y (0 = top). Spec: Core/Diagram, Coordinate System."""
        w, h = self.max_x - self.min_x, self.max_y - self.min_y
        return (x - self.min_x) / w, (y - self.min_y) / h


def _owner(el) -> str | None:
    p = el.getparent()
    while p is not None:
        if p.tag == "Object":
            r = refs(p, "Represents")
            if r and local(p.get("type")) != "Diagram":
                return r[0]
        p = p.getparent()
    return None


def _transform(px, py, pos, rot_deg, sx, sy, mirrored):
    if mirrored:
        px = -px
    px, py = px * sx, py * sy
    a = math.radians(rot_deg)
    return pos[0] + px * math.cos(a) - py * math.sin(a), pos[1] + px * math.sin(a) + py * math.cos(a)


def _ellipse_points(cx, cy, rx, ry, rot, n=16, start=0.0, end=360.0):
    a = math.radians(rot)
    out = []
    sweep = (end - start) % 360 or 360
    full = sweep >= 360
    steps = n if full else max(4, int(n * sweep / 360) + 1)
    for i in range(steps if full else steps + 1):
        t = math.radians(start) + math.radians(sweep) * i / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)))
    return out


def _shape_primitives(shape, owner, pos, rot, sx, sy, mirrored) -> list[Primitive]:
    out = []
    for prim in components(shape, "Primitives"):
        t = local(prim.get("type"))
        if t == "PolyLine":
            pts = [_transform(x, y, pos, rot, sx, sy, mirrored) for x, y in data_points(prim, "Points")]
            out.append(Primitive("polyline", pts, owner))
        elif t in ("Ellipse", "EllipseArc"):
            c = data_points(prim, "Center")[0]
            rx, ry = data_float(prim, "HorizontalSemiAxis"), data_float(prim, "VerticalSemiAxis")
            arc = t == "EllipseArc"
            span = (data_float(prim, "StartAngle"), data_float(prim, "EndAngle")) if arc else (0.0, 360.0)
            local_pts = _ellipse_points(c[0], c[1], rx, ry, data_float(prim, "Rotation"), 32, *span)
            pts = [_transform(x, y, pos, rot, sx, sy, mirrored) for x, y in local_pts]
            out.append(Primitive("polyline", pts, owner, closed=not arc))
    return out


def read_sheet(root) -> Sheet:
    ids = index_ids(root)
    dia = next(o for o in root.iter("Object") if o.get("type") == "Core/Diagram.Diagram")
    sheet = Sheet(
        data_float(dia, "MinX"), data_float(dia, "MinY"), data_float(dia, "MaxX"), data_float(dia, "MaxY"), []
    )
    node_pos = {}
    for o in dia.iter("Object"):
        if local(o.get("type")) in ("PipingNodePosition", "InstrumentationNodePosition") and o.get("id"):
            pts = data_points(o, "Position")
            if pts:
                node_pos[o.get("id")] = pts[0]
    for o in dia.iter("Object"):
        t = local(o.get("type"))
        owner = _owner(o)
        n0 = len(sheet.primitives)
        if t == "PolyLine" and not _inside_shape(o):
            pts = data_points(o, "Points")
            closed = len(pts) > 3 and pts[0] == pts[-1]
            sheet.primitives.append(Primitive("polyline", pts[:-1] if closed else pts, owner, closed=closed))
        elif t in ("Ellipse", "EllipseArc") and not _inside_shape(o):
            c = data_points(o, "Center")[0]
            rx, ry = data_float(o, "HorizontalSemiAxis"), data_float(o, "VerticalSemiAxis")
            sheet.primitives.append(
                Primitive(
                    "polyline", _ellipse_points(c[0], c[1], rx, ry, data_float(o, "Rotation")), owner, closed=True
                )
            )
        elif t == "Text":
            pos = data_points(o, "Position")
            if pos:
                sheet.primitives.append(
                    Primitive(
                        "text",
                        pos,
                        owner,
                        text=data_str(o, "Text") or "",
                        size=data_float(o, "Size", 2.5),
                        rotation=data_float(o, "Rotation"),
                        extra={"align": data_str(o, "Alignment") or "CenterCenter"},
                    )
                )
        elif t == "ShapeUsage":
            shape_id = refs(o, "Shape")
            if shape_id and shape_id[0] in ids:
                pos = data_points(o, "Position")[0]
                mirrored = (data_str(o, "IsMirrored") or "false") == "true"
                sheet.primitives += _shape_primitives(
                    ids[shape_id[0]],
                    owner,
                    pos,
                    data_float(o, "Rotation"),
                    data_float(o, "ScaleX", 1),
                    data_float(o, "ScaleY", 1),
                    mirrored,
                )
        elif t == "ConnectorLine":
            s, tg = refs(o, "Source"), refs(o, "Target")
            pts = (
                ([node_pos[s[0]]] if s and s[0] in node_pos else [])
                + data_points(o, "InnerPoints")
                + ([node_pos[tg[0]]] if tg and tg[0] in node_pos else [])
            )
            if len(pts) >= 2:
                sheet.primitives.append(Primitive("polyline", pts, owner, extra={"connector": True}))
        if len(sheet.primitives) > n0 and _in_label(o):
            for prim in sheet.primitives[n0:]:
                prim.extra["label"] = True
        if len(sheet.primitives) > n0 and _in_annotation(o):
            for prim in sheet.primitives[n0:]:
                prim.extra["annotation"] = True
    return sheet


ANNOTATION_GROUP = "Annotation_"  # id prefix of the drawing group holding one annotation (fresh.py)


def _in_annotation(el) -> bool:
    """Inside a group that holds a note, set point, table or the border rather than an item's drawing."""
    p = el.getparent()
    while p is not None:
        if p.tag == "Object" and (p.get("id") or "").startswith(ANNOTATION_GROUP):
            return True
        p = p.getparent()
    return False


def _in_label(el) -> bool:
    p = el.getparent()
    while p is not None:
        if p.tag == "Object" and local(p.get("type")).endswith("Label"):
            return True
        p = p.getparent()
    return False


def _inside_shape(el) -> bool:
    p = el.getparent()
    while p is not None:
        if p.tag == "Object" and local(p.get("type")) in ("Shape", "ShapeCatalogue"):
            return True
        p = p.getparent()
    return False


def owner_bboxes(sheet: Sheet, include_text: bool = False) -> dict[str, list[float]]:
    """Normalized [x0, y0, x1, y1] per represented plant object."""
    acc: dict[str, list[float]] = {}
    for p in sheet.primitives:
        if (
            p.owner is None
            or (p.kind == "text" and not include_text)
            or p.extra.get("label")
            or p.extra.get("annotation")
        ):
            continue
        for x, y in p.points:
            nx, ny = sheet.normalize(x, y)
            b = acc.setdefault(p.owner, [nx, ny, nx, ny])
            b[0], b[1], b[2], b[3] = min(b[0], nx), min(b[1], ny), max(b[2], nx), max(b[3], ny)
    return acc
