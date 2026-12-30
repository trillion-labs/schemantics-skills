"""Export a sheet that has no original DEXPI file (e.g. imported from a scan): build DEXPI 2.0.1 from scratch."""

from __future__ import annotations

import re

from lxml import etree

from ...model.plant import normalize_tag
from ..classes import UNCLASSIFIED_SUPER, component_number_property, qualified
from ..ids import mint_dexpi_id
from ..xml import set_string
from .emit import ensure_shape, point, representation, to_mm
from .symbols import SHEET_MM, place_symbol

PIPE_STROKE = """<Data property="Stroke"><AggregatedDataValue type="Core/Diagram.Stroke">
<Data property="Color"><AggregatedDataValue type="Core/Diagram.Color"><Data property="B"><Integer>0</Integer></Data>
<Data property="G"><Integer>0</Integer></Data><Data property="R"><Integer>0</Integer></Data></AggregatedDataValue></Data>
<Data property="DashStyle"><DataReference data="Core/Diagram.DashStyle.Solid"/></Data>
<Data property="Width"><Double>0.5</Double></Data></AggregatedDataValue></Data>"""
HEADER = """<Model name="schemantics" uri="https://schemantics.ai/plant">
  <Import prefix="Core" source="https://data.dexpi.org/models/2.0.1/Core.xml"/>
  <Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>
</Model>"""
LOCATION = {"field": "Field", "control-room": "CentralLocation", "local-panel": "ControlPanel"}  # DEXPI 2.0.1 literals


def _comp(parent, prop: str):
    c = parent.find(f"Components[@property='{prop}']")
    return c if c is not None else etree.SubElement(parent, "Components", property=prop)


def _ref(obj, prop: str, target: str) -> None:
    etree.SubElement(obj, "References", objects=f"#{target}", property=prop)


# Unclassified* are plant-model placeholders, not DEXPI classes. Their DEXPI bases are abstract, so the file
# declares each one as a local concrete class (as pid-to-kg's own export does).


def _type(cls: str, package: str) -> str:
    if cls in UNCLASSIFIED_SUPER:
        return f"/{cls}"
    return qualified(cls) or f"{package}.{cls}"


def _declare_local_classes(root) -> None:
    used = {o.get("type")[1:] for o in root.iter("Object") if (o.get("type") or "").startswith("/")}
    at = max(i for i, el in enumerate(root) if el.tag == "Import") + 1
    for k, name in enumerate(sorted(used & set(UNCLASSIFIED_SUPER))):
        root.insert(at + k, etree.Element("ConcreteClass", name=name, superTypes=UNCLASSIFIED_SUPER[name]))


def _prune_empty(root) -> None:
    """DEXPI forbids an empty Components element (e.g. a pipe with nothing drawn on it has no segment Items)."""
    for c in reversed(list(root.iter("Components"))):
        if len(c) == 0:
            c.getparent().remove(c)


def _ident(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "_", s)
    return s if re.match(r"[A-Za-z_]", s) else f"_{s}"


def _segment_id(line: dict, k: int) -> str:
    return _ident(line.get("dexpi_id") or f"Segment_{k}")


def fresh_object_ids(sheet: dict) -> dict[str, str]:
    """DEXPI id -> plant uid for the objects export_fresh writes (items and pipe segments), so a drawing made from
    the export can be matched back to the plant."""
    out = {_ident(i.get("dexpi_id") or mint_dexpi_id(i["class"], i["uid"])): i["uid"] for i in sheet.get("items") or []}
    for k, line in enumerate(sheet.get("lines") or [], start=1):
        out[_segment_id(line, k)] = line["uid"]
    return out


def export_fresh(sheet: dict):
    from ..._vendor.pidkg.validate import validate_bytes as _validate
    from ..overlay import ExportInvalid, ExportResult

    report: list[str] = []
    root = etree.fromstring(HEADER)
    eng = etree.SubElement(root, "Object", type="Core/EngineeringModel")
    pm = etree.SubElement(_comp(eng, "ConceptualModel"), "Object", id="PlantModel1", type="Plant/PlantModel")
    dia = etree.SubElement(_comp(eng, "Diagram"), "Object", type="Core/Diagram.Diagram")
    for prop, v in (("MaxX", SHEET_MM[0]), ("MaxY", SHEET_MM[1]), ("MinX", 0.0), ("MinY", 0.0)):
        d = etree.SubElement(dia, "Data", property=prop)
        etree.SubElement(d, "Double").text = repr(float(v))
    set_string(dia, "Name", sheet["sheet"].get("title") or sheet["sheet"]["drawing_number"])
    _ref(dia, "Represents", "PlantModel1")
    dia.insert(
        0,
        etree.fromstring(
            '<Data property="BackgroundColor"><AggregatedDataValue type="Core/Diagram.Color">'
            '<Data property="B"><Integer>255</Integer></Data><Data property="G"><Integer>255</Integer></Data>'
            '<Data property="R"><Integer>255</Integer></Data></AggregatedDataValue></Data>'
        ),
    )
    groups = _comp(dia, "Groups")
    catalogue = etree.SubElement(_comp(eng, "ShapeCatalogues"), "Object", type="Core/Diagram.ShapeCatalogue")
    set_string(catalogue, "Name", "Schemantics")
    extent = (0.0, 0.0) + SHEET_MM

    items = {i["uid"]: i for i in sheet["items"]}
    ids = fresh_object_ids(sheet)
    did = {uid: dexpi_id for dexpi_id, uid in ids.items() if uid in items}
    node_of: dict[str, list[str]] = {}
    nozzle_count: dict[str, int] = {}

    def draw(item: dict, nodes: tuple[str, ...] = ()) -> None:
        pl = place_symbol(item["class"], item["position"]["bbox"], item["kind"], item.get("location"))
        groups.append(representation(did[item["uid"]], ensure_shape(catalogue, pl), pl, extent, nodes))
        for extra in item.get("also_at") or []:  # the same item drawn again on this sheet: another symbol, one object
            pl2 = place_symbol(item["class"], extra["bbox"], item["kind"], item.get("location"))
            groups.append(representation(did[item["uid"]], ensure_shape(catalogue, pl2), pl2, extent))

    # equipment
    tagged = _comp(pm, "TaggedPlantItems")
    equipment_el = {}
    for uid, it in items.items():
        if it["kind"] != "equipment":
            continue
        el = etree.SubElement(tagged, "Object", id=did[uid], type=_type(it["class"], "Plant/ProcessEquipment"))
        if it.get("tag"):
            set_string(el, "TagName", it["tag"])
        equipment_el[uid] = el
        draw(it)

    def nozzle_for(equip_uid: str) -> tuple[str, str]:
        n = nozzle_count[equip_uid] = nozzle_count.get(equip_uid, 0) + 1
        nid = f"{did[equip_uid]}_N{n}"
        nz = etree.SubElement(
            _comp(equipment_el[equip_uid], "Nozzles"), "Object", id=nid, type="Plant/ProcessEquipment.Nozzle"
        )
        nodes = etree.SubElement(nz, "Components", property="Nodes")
        etree.SubElement(nodes, "Object", id=f"{nid}_Node1", type="Plant/Piping.PipingNode")
        set_string(nz, "SubTagName", f"N{n}")
        return nid, f"{nid}_Node1"

    # piping
    systems = _comp(pm, "PipingNetworkSystems")
    for k, line in enumerate(sheet.get("lines") or [], start=1):
        sys_el = etree.SubElement(
            systems, "Object", id=f"PipingNetworkSystem_{k}", type="Plant/Piping.PipingNetworkSystem"
        )
        if line.get("line_number"):
            set_string(sys_el, "LineNumber", line["line_number"])
        seg = etree.SubElement(
            _comp(sys_el, "Segments"),
            "Object",
            id=_segment_id(line, k),
            type="Plant/Piping.PipingNetworkSegment",
        )
        seg_items = _comp(seg, "Items")
        chain: list[tuple[str, str, str]] = []  # (item id, in-node, out-node)

        def end(ref: dict) -> tuple[str, str, str] | None:
            if "item" in ref and ref["item"] in equipment_el:
                nid, node = nozzle_for(ref["item"])
                return nid, node, node
            if "item" in ref and ref["item"] in node_of:
                n = node_of[ref["item"]]
                return did[ref["item"]], n[0], n[-1]
            if "connector" in ref:
                cid = _ident(f"OPC_{ref['connector'][-10:]}")
                direction = "In" if ref is line["from"] else "Out"
                c = etree.SubElement(
                    seg_items, "Object", id=cid, type=f"Plant/Piping.Flow{direction}PipeOffPageConnector"
                )
                nodes = etree.SubElement(c, "Components", property="Nodes")
                etree.SubElement(nodes, "Object", id=f"{cid}_Node1", type="Plant/Piping.PipingNode")
                return cid, f"{cid}_Node1", f"{cid}_Node1"
            return None

        def component(uid: str) -> tuple[str, str, str]:
            """Write a valve or fitting into this segment once; returns (id, inlet node, outlet node)."""
            it = items[uid]
            el = etree.SubElement(seg_items, "Object", id=did[uid], type=_type(it["class"], "Plant/Piping"))
            number_prop = component_number_property(it["class"])
            if it.get("tag") and number_prop:
                set_string(el, number_prop, it["tag"])
            nodes = etree.SubElement(el, "Components", property="Nodes")
            n1, n2 = f"{did[uid]}_Node1", f"{did[uid]}_Node2"
            etree.SubElement(nodes, "Object", id=n1, type="Plant/Piping.PipingNode")
            etree.SubElement(nodes, "Object", id=n2, type="Plant/Piping.PipingNode")
            node_of[uid] = [n1, n2]
            draw(it, (n1, n2))
            return did[uid], n1, n2

        start = end(line["from"])
        for uid in line["path"]:
            chain.append(component(uid))
        stop = end(line["to"])
        to_item = line["to"].get("item")
        if stop is None and to_item in items and items[to_item]["kind"] == "piping_component":
            stop = component(to_item)  # a valve that ends the line (e.g. flanged straight onto a tank) is written here
        seq = ([start] if start else []) + chain + ([stop] if stop else [])
        conns = _comp(seg, "Connections")
        # no pipe drawn (a valve flanged straight onto a nozzle): DEXPI's DirectPipingConnection, not an invented pipe
        connection_type = (
            "Plant/Piping.DirectPipingConnection" if line.get("connection") == "direct" else "Plant/Piping.Pipe"
        )
        if len(seq) < 2:
            pipe = etree.SubElement(conns, "Object", id=f"{seg.get('id')}_Pipe1", type=connection_type)
            if start:  # only the upstream end is drawn
                _ref(pipe, "SourceItem", start[0])
                _ref(pipe, "SourceNode", start[2])
            elif stop:  # only the downstream end is drawn (e.g. from the sheet edge to a flag)
                _ref(pipe, "TargetItem", stop[0])
                _ref(pipe, "TargetNode", stop[1])
        for n, (a, b) in enumerate(zip(seq, seq[1:]), start=1):
            pipe = etree.SubElement(conns, "Object", id=f"{seg.get('id')}_Pipe{n}", type=connection_type)
            _ref(pipe, "SourceItem", a[0])
            _ref(pipe, "SourceNode", a[2])
            _ref(pipe, "TargetItem", b[0])
            _ref(pipe, "TargetNode", b[1])
        if start:
            _ref(seg, "SourceItem", start[0])
            _ref(seg, "SourceNode", start[2])
        if stop:
            _ref(seg, "TargetItem", stop[0])
            _ref(seg, "TargetNode", stop[1])
        pts = pipe_points(line, sheet, items)
        if len(pts) >= 2:  # the pipe as drawn: one connector line representing the segment
            g = etree.SubElement(groups, "Object", type="Core/Diagram.RepresentationGroup")
            static = etree.SubElement(_comp(g, "Groups"), "Object", type="Core/Diagram.Static")
            cl = etree.SubElement(_comp(static, "Elements"), "Object", type="Core/Diagram.ConnectorLine")
            inner = etree.SubElement(cl, "Data", property="InnerPoints")
            for x, y in pts:
                inner.append(point(*to_mm(x, y, extent)))
            cl.append(etree.fromstring(PIPE_STROKE))
            _ref(g, "Represents", seg.get("id"))

    # instruments
    pifs = _comp(pm, "ProcessInstrumentationFunctions")
    for uid, it in items.items():
        if it["kind"] != "instrument" or uid in node_of:  # in-line elements were written as pipe parts above
            continue
        el = etree.SubElement(pifs, "Object", id=did[uid], type="Plant/Instrumentation.ProcessInstrumentationFunction")
        m = re.match(r"^([A-Z])([A-Z]*)-?(.*)$", normalize_tag(it.get("tag") or it.get("name") or "X"))
        if m:
            set_string(el, "ProcessInstrumentationFunctionCategory", m.group(1))
            if m.group(2):
                set_string(el, "ProcessInstrumentationFunctions", m.group(2))
            if m.group(3):
                set_string(el, "ProcessInstrumentationFunctionNumber", m.group(3))
        loc = etree.SubElement(el, "Data", property="Location")
        etree.SubElement(
            loc,
            "DataReference",
            data=f"Plant/Enumerations.LocationClassification.{LOCATION.get(it.get('location'), 'Field')}",
        )
        draw(it)
    from ..signals import add_signal

    for sig in sheet.get("signals") or []:
        src, tgt = items.get(sig["from"]), items.get(sig["to"])
        name = f"signal {(src or {}).get('tag') or sig['from']} → {(tgt or {}).get('tag') or sig['to']}"
        why = (
            add_signal(root, sig, src, tgt, did[src["uid"]], did[tgt["uid"]], extent)
            if src and tgt
            else "an end is not on this drawing"
        )
        if why:
            report.append(f"{name}: not written ({why})")
        elif sig.get("purpose") not in ("control", "measurement"):
            report.append(f"{name}: purpose '{sig['purpose']}' not kept (DEXPI 2.0.1 has no property for it)")
    if sheet.get("loops"):
        report.append(f"not exported yet: {len(sheet['loops'])} loop(s) on a sheet without an original DEXPI file")

    _write_labels(root, groups, sheet, ids)
    _write_annotations(groups, sheet, ids)

    import datetime as dt

    from ... import __version__

    stamp = etree.SubElement(eng, "Data", property="ExportDateTime")
    etree.SubElement(stamp, "DateTime").text = dt.datetime.now().replace(microsecond=0).isoformat()
    set_string(eng, "OriginatingSystemName", "schemantics-skills")
    set_string(eng, "OriginatingSystemVendorName", "Trillion Labs")
    set_string(eng, "OriginatingSystemVersion", __version__)
    _prune_empty(root)
    _declare_local_classes(root)
    xml = etree.tostring(root, encoding="utf-8")
    result = _validate(xml)
    if not result.ok:
        raise ExportInvalid([*result.xsd_errors, *result.model_errors])
    return ExportResult(xml, report)


LABEL_ATTRIBUTES = {
    "tag": ("TagName",),
    "letters": ("ProcessInstrumentationFunctionCategory", "ProcessInstrumentationFunctions"),
    "number": ("ProcessInstrumentationFunctionNumber",),
}


def _write_labels(root, groups, sheet: dict, ids: dict[str, str]) -> None:
    """Tags, line numbers, valve sizes and off-page connectors as Core/Diagram.Text in the drawing (see labels.py)."""
    from ..geometry import read_sheet
    from .emit import point, stroke, text_object
    from .labels import plan_labels

    dexpi_of = {uid: dexpi_id for dexpi_id, uid in ids.items()}
    by_owner: dict[str, list] = {}
    for lb in plan_labels(read_sheet(root), ids, sheet):
        rep = dexpi_of[lb["uid"]]
        els = by_owner.setdefault(rep, [])
        attrs = LABEL_ATTRIBUTES.get(lb["part"], ())
        els.append(text_object(lb["text"], lb["x"], lb["y"], round(lb["size"], 2), rep, attrs, lb["rotation"]))
        if lb.get("box"):
            x0, y0, x1, y1 = lb["box"]
            pl = etree.Element("Object", type="Core/Diagram.PolyLine")
            d = etree.SubElement(pl, "Data", property="Points")
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)):
                d.append(point(x, y))
            pl.append(stroke())
            els.append(pl)
    for rep, els in by_owner.items():
        g = etree.SubElement(groups, "Object", type="Core/Diagram.RepresentationGroup")
        static = etree.SubElement(_comp(g, "Groups"), "Object", type="Core/Diagram.Static")
        comps = _comp(static, "Elements")
        for el in els:
            comps.append(el)
        _ref(g, "Represents", rep)


from ..geometry import ANNOTATION_GROUP  # noqa: E402

BOXED = {"tie_in", "notes_block", "table", "border", "stamp"}


def _write_annotations(groups, sheet: dict, ids: dict[str, str]) -> None:
    """Notes, set points, spec breaks, tables and the border as plain text and boxes, one group each; a group
    represents the item or line the annotation belongs to, when it is on this sheet."""
    from .emit import point, stroke, text_object

    dexpi_of = {uid: dexpi_id for dexpi_id, uid in ids.items()}
    for a in sheet.get("annotations") or []:
        (x0, y0), (x1, y1) = to_mm(*a["bbox"][:2]), to_mm(*a["bbox"][2:])
        els = []
        if a["kind"] in BOXED:
            pl = etree.Element("Object", type="Core/Diagram.PolyLine")
            d = etree.SubElement(pl, "Data", property="Points")
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)):
                d.append(point(x, y))
            pl.append(stroke())
            els.append(pl)
        rows = [r for r in (a.get("text") or "").split("\n") if r.strip()]
        if rows:
            turned = abs(a.get("rotation") or 0) % 180 == 90
            across, down = (y1 - y0, x1 - x0) if turned else (x1 - x0, y1 - y0)
            size = round(max(1.2, min(2.5, down / (len(rows) * 1.4), across / max(len(r) for r in rows) * 1.6)), 2)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            for k, row in enumerate(rows):
                off = (k - (len(rows) - 1) / 2) * size * 1.4
                x, y = (cx - off, cy) if turned else (cx, cy + off)
                els.append(text_object(row, x, y, size, "", (), a.get("rotation") or 0.0))
        if not els:
            continue
        gid, rep = ANNOTATION_GROUP + a["uid"], dexpi_of.get(a.get("attached_to"))
        if rep:  # belongs to an item or line: a group that represents it
            g = etree.SubElement(groups, "Object", id=gid, type="Core/Diagram.RepresentationGroup")
            static = etree.SubElement(_comp(g, "Groups"), "Object", type="Core/Diagram.Static")
        else:  # free text on the sheet
            static = etree.SubElement(groups, "Object", id=gid, type="Core/Diagram.Static")
        comps = _comp(static, "Elements")
        for el in els:
            comps.append(el)
        if rep:
            _ref(g, "Represents", rep)


def _centre(bbox) -> tuple[float, float]:
    return (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2


def pipe_points(line: dict, sheet: dict, items: dict) -> list[tuple[float, float]]:
    """Where a pipe runs on the sheet (normalized, y down): the route read from the drawing if there is one,
    otherwise through its ends and in-line items in flow order, with right-angle bends."""
    if line.get("route") and len(line["route"]) >= 2:
        return [tuple(p) for p in line["route"]]
    ends = {o["uid"]: o for k in ("connectors", "boundaries") for o in sheet.get(k) or []}
    lines = {ln["uid"]: ln for ln in sheet.get("lines") or []}

    def at(ref: dict, seen: frozenset = frozenset()) -> tuple[float, float] | None:
        uid = ref.get("item") or ref.get("connector") or ref.get("boundary")
        obj = items.get(uid) or ends.get(uid)
        if obj and (obj.get("position") or {}).get("bbox"):
            return _centre(obj["position"]["bbox"])
        if ref.get("after") in items:
            return _centre(items[ref["after"]]["position"]["bbox"])
        other = lines.get(ref.get("line"))
        if other and other["uid"] not in seen:  # a tee: where the other pipe starts
            return at(other["from"], seen | {other["uid"]})
        return None

    stops = [at(line["from"])] + [_centre(items[u]["position"]["bbox"]) for u in line.get("path") or [] if u in items]
    stops = [p for p in stops + [at(line["to"])] if p is not None]
    out: list[tuple[float, float]] = []
    for p in stops:
        if out and abs(p[0] - out[-1][0]) > 1e-6 and abs(p[1] - out[-1][1]) > 1e-6:
            out.append((p[0], out[-1][1]))  # across, then down
        if not out or p != out[-1]:
            out.append(p)
    return out
