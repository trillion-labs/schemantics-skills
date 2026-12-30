"""Write DEXPI 2.0.1 diagram objects: symbol shapes, placed symbols and node positions."""

from __future__ import annotations

from lxml import etree

from .symbols import SHEET_MM, Placement, primitives

BLACK_STROKE = """<Data property="Stroke"><AggregatedDataValue type="Core/Diagram.Stroke">
<Data property="Color"><AggregatedDataValue type="Core/Diagram.Color"><Data property="B"><Integer>0</Integer></Data>
<Data property="G"><Integer>0</Integer></Data><Data property="R"><Integer>0</Integer></Data></AggregatedDataValue></Data>
<Data property="DashStyle"><DataReference data="Core/Diagram.DashStyle.Solid"/></Data>
<Data property="Width"><Double>0.25</Double></Data></AggregatedDataValue></Data>"""


def _num(tag: str, v: float):
    e = etree.Element(tag)
    e.text = repr(float(v)) if tag == "Double" else str(int(v))
    return e


def data(parent, prop: str, child) -> None:
    d = etree.SubElement(parent, "Data", property=prop)
    d.append(child)


def double(v: float):
    return _num("Double", v)


def point(x: float, y: float):
    a = etree.Element("AggregatedDataValue", type="Core/Diagram.Point")
    data(a, "X", double(x))
    data(a, "Y", double(y))
    return a


def stroke(template=None):
    if template is not None:
        return etree.fromstring(etree.tostring(template))
    return etree.fromstring(BLACK_STROKE)


def shape_object(shape_id: str, sym_name: str, prims: list[dict], stroke_tpl=None):
    sh = etree.Element("Object", id=shape_id, type="Core/Diagram.Shape")
    nd = etree.SubElement(sh, "Data", property="Name")
    etree.SubElement(nd, "String").text = sym_name
    comps = etree.SubElement(sh, "Components", property="Primitives")
    for prim in prims:
        if "polyline" in prim:
            o = etree.SubElement(comps, "Object", type="Core/Diagram.PolyLine")
            d = etree.SubElement(o, "Data", property="Points")
            for x, y in prim["polyline"]:
                d.append(point(x, -y))  # library symbols are drawn y up; DEXPI y points down
            o.append(stroke(stroke_tpl))
        elif "ellipse" in prim:
            cx, cy, rx, ry = prim["ellipse"]
            o = etree.SubElement(comps, "Object", type="Core/Diagram.Ellipse")
            c = etree.SubElement(o, "Data", property="Center")
            c.append(point(cx, -cy))
            fs = etree.SubElement(o, "Data", property="FillStyle")
            etree.SubElement(fs, "DataReference", data="Core/Diagram.FillStyle.Transparent")
            data(o, "HorizontalSemiAxis", double(rx))
            data(o, "Rotation", double(0))
            o.append(stroke(stroke_tpl))
            data(o, "VerticalSemiAxis", double(ry))
    reg = etree.SubElement(sh, "Data", property="SymbolRegistrationNumber")
    etree.SubElement(reg, "String").text = f"SCHEMANTICS.{sym_name}"
    return sh


def ensure_shape(catalogue, placement: Placement, stroke_tpl=None) -> str:
    sid = f"Schemantics_{placement.symbol.name}"
    shapes = catalogue.find("Components[@property='Shapes']")
    if shapes is None:
        shapes = etree.SubElement(catalogue, "Components", property="Shapes")
    if shapes.find(f"Object[@id='{sid}']") is None:
        shapes.append(shape_object(sid, placement.symbol.name, primitives(placement.symbol), stroke_tpl))
    return sid


def to_mm(nx: float, ny: float, extent=(0.0, 0.0) + SHEET_MM) -> tuple[float, float]:
    """Normalized (y down) -> DEXPI sheet millimetres (y down too). extent = (min_x, min_y, max_x, max_y)."""
    x0, y0, x1, y1 = extent
    return x0 + nx * (x1 - x0), y0 + ny * (y1 - y0)


def text_object(
    value: str, x: float, y: float, size: float, represents: str, attributes: tuple[str, ...], rotation: float = 0.0
):
    """A centred Core/Diagram.Text that shows attributes of `represents`, written like the DEXPI reference P&ID's
    instrument labels (the Text string is what is shown; the template says which attributes it comes from)."""
    o = etree.Element("Object", type="Core/Diagram.Text")
    al = etree.SubElement(o, "Data", property="Alignment")
    etree.SubElement(al, "DataReference", data="Core/Diagram.TextAlignment.CenterCenter")
    color = etree.SubElement(o, "Data", property="Color")
    c = etree.SubElement(color, "AggregatedDataValue", type="Core/Diagram.Color")
    for ch in ("B", "G", "R"):
        data(c, ch, _num("Integer", 0))
    font = etree.SubElement(o, "Data", property="Font")
    etree.SubElement(font, "String").text = "Calibri"
    pos = etree.SubElement(o, "Data", property="Position")
    pos.append(point(x, y))
    data(o, "Rotation", double(rotation))
    data(o, "Size", double(size))
    tpl = etree.SubElement(o, "Components", property="Template")
    tt = etree.SubElement(tpl, "Object", type="Core/Diagram.TextTemplate")
    frags = etree.SubElement(tt, "Components", property="Fragments")
    for name in attributes:
        a = etree.SubElement(frags, "Object", type="Core/Diagram.AttributeRepresentation")
        n = etree.SubElement(a, "Data", property="AttributeName")
        etree.SubElement(n, "String").text = name
        etree.SubElement(a, "References", objects=f"#{represents}", property="Object")
        ty = etree.SubElement(a, "Data", property="Type")
        etree.SubElement(ty, "DataReference", data="Core/Diagram.AttributeRepresentationType.Value")
    txt = etree.SubElement(o, "Data", property="Text")
    etree.SubElement(txt, "String").text = value
    return o


def instrument_label(represents: str, letters: str, number: str, placement: Placement, extent) -> list:
    """Letters above and number below the centre of an instrument bubble, as on the sheet."""
    cx, cy = to_mm(placement.cx, placement.cy, extent)
    r = placement.symbol.size[1] * placement.scale / 2
    size = round(min(3.0, r * 0.6), 2)
    out = []
    if letters:
        out.append(
            text_object(
                letters,
                cx,
                cy - r * 0.35,
                size,
                represents,
                ("ProcessInstrumentationFunctionCategory", "ProcessInstrumentationFunctions"),
            )
        )
    if number:
        out.append(text_object(number, cx, cy + r * 0.35, size, represents, ("ProcessInstrumentationFunctionNumber",)))
    return out


def representation(
    represents: str, shape_id: str, placement: Placement, extent, node_ids: tuple[str, ...] = (), texts: list = ()
):
    """A RepresentationGroup for one plant object: node positions (left/right of the symbol), the placed symbol and
    any texts drawn with it."""
    g = etree.Element("Object", type="Core/Diagram.RepresentationGroup")
    groups = etree.SubElement(g, "Components", property="Groups")
    import math

    cx, cy = to_mm(placement.cx, placement.cy, extent)
    half = placement.symbol.size[0] * placement.scale / 2
    rad = math.radians(placement.rotation)
    for k, nid in enumerate(node_ids):
        ng = etree.SubElement(groups, "Object", type="Core/Diagram.RepresentationGroup")
        npos = etree.SubElement(ng, "Components", property="NodePositions")
        pos = etree.SubElement(npos, "Object", type="Plant/Diagram.PipingNodePosition")
        etree.SubElement(pos, "References", objects=f"#{nid}", property="Node")
        pd = etree.SubElement(pos, "Data", property="Position")
        sign = -1 if k == 0 else 1
        pd.append(
            point(cx + sign * half * math.cos(rad), cy - sign * half * math.sin(rad))
        )  # rotation is anticlockwise
        etree.SubElement(ng, "References", objects=f"#{nid}", property="Represents")
    static = etree.SubElement(groups, "Object", type="Core/Diagram.Static")
    els = etree.SubElement(static, "Components", property="Elements")
    su = etree.SubElement(els, "Object", type="Core/Diagram.ShapeUsage")
    mirrored = etree.SubElement(su, "Data", property="IsMirrored")
    etree.SubElement(mirrored, "Boolean").text = "false"
    p = etree.SubElement(su, "Data", property="Position")
    p.append(point(cx, cy))
    data(su, "Rotation", double(-placement.rotation))  # Placement turns anticlockwise; DEXPI angles are clockwise
    data(su, "ScaleX", double(placement.scale))
    data(su, "ScaleY", double(placement.scale))
    etree.SubElement(su, "References", objects=f"#{shape_id}", property="Shape")
    for txt in texts:
        els.append(txt)
    etree.SubElement(g, "References", objects=f"#{represents}", property="Represents")
    return g
