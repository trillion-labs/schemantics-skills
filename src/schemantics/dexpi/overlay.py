"""Plant sheet + original DEXPI file -> DEXPI 2.0.1 export (the overlay, spec §2).

Re-project the original as a baseline (uids matched by dexpi_id), diff it against the current sheet, apply each
change to a copy of the original, validate, return the bytes. Unchanged objects stay byte-identical.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from lxml import etree

from schemantics._vendor.pidkg.validate import validate_bytes

from ..model.diff import diff_plants
from ..model.plant import Plant
from .ids import mint_dexpi_id
from .project import project
from .xml import components, index_ids, parse, refs, set_string


class ExportInvalid(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


class ExportUnsupported(Exception):
    pass


@dataclass
class ExportResult:
    xml: bytes
    report: list[str] = field(default_factory=list)


def _single(sheet: dict) -> Plant:
    return Plant(index={}, sheets={"s": sheet})


def export_sheet(sheet: dict, source: bytes | None) -> ExportResult:
    if source is None:
        from .graphics.fresh import export_fresh  # scan sheets: built from scratch (Task 5)

        return export_fresh(sheet)
    baseline = project(source, drawing_number=sheet["sheet"]["drawing_number"], existing=sheet)
    d = diff_plants(_single(baseline), _single(sheet))
    if not (any(d["added"].values()) or any(d["removed"].values()) or d["changed"]):
        return ExportResult(source, [])
    root = parse(source)
    ov = _Overlay(root, sheet, baseline)
    ov.apply(d)
    xml = etree.tostring(root, encoding="utf-8")
    result = validate_bytes(xml)
    if not result.ok:
        raise ExportInvalid([*result.xsd_errors, *result.model_errors])
    return ExportResult(xml, ov.report)


class _Overlay:
    def __init__(self, root, sheet: dict, baseline: dict):
        self.root = root
        self.ids = index_ids(root)
        self.sheet = sheet
        self.objs = {
            o["uid"]: o
            for t in ("items", "lines", "signals", "loops", "connectors", "boundaries")
            for o in sheet.get(t) or []
        }
        self.base = {o["uid"]: o for t in ("items", "lines") for o in baseline.get(t) or []}
        self.report: list[str] = []
        self.handled: set[str] = set()

    def did(self, uid: str) -> str:
        o = self.objs.get(uid) or self.base.get(uid)
        return o.get("dexpi_id") or mint_dexpi_id(o.get("class", "Object"), uid)

    def apply(self, d: dict) -> None:
        added_items = {a["uid"] for a in d["added"]["items"]}
        for ch in d["changed"]:
            if ch["type"] == "line" and "path" in ch["fields"]:
                old, new = ch["fields"]["path"]
                for pos, uid in enumerate(new):
                    if uid in added_items and uid not in old:
                        self._insert_component(ch["uid"], new, pos)
                        self.handled.add(uid)
                rest = {k: v for k, v in ch["fields"].items() if k != "path"}
                if rest:
                    self.report.append(f"not exported yet: line {ch['uid']} fields {sorted(rest)}")
            elif ch["type"] == "item" and set(ch["fields"]) <= {"tag"}:
                self._retag(ch["uid"], ch["fields"]["tag"][1])
            else:
                self.report.append(f"not exported yet: {ch['type']} {ch['uid']} fields {sorted(ch['fields'])}")
        for a in d["added"]["items"]:
            if a["uid"] not in self.handled:
                self.report.append(f"not exported yet: added item {a['uid']}")
        for kind, entries in d["removed"].items():
            for r in entries:
                self.report.append(f"not exported yet: removed {kind[:-1]} {r['uid']}")
        for kind in ("lines", "signals", "loops", "connectors", "boundaries"):
            for a in d["added"][kind]:
                self.report.append(f"not exported yet: added {kind[:-1]} {a['uid']}")

    def _retag(self, uid: str, tag: str | None) -> None:
        obj = self.ids.get(self.did(uid))
        item = self.objs[uid]
        if obj is None:
            return
        prop = {"equipment": "TagName"}.get(item["kind"], "PipingComponentNumber")
        if item["kind"] == "instrument":
            self.report.append(f"not exported yet: instrument retag {tag}")
            return
        set_string(obj, prop, tag or "")

    def _insert_component(self, line_uid: str, path: list[str], pos: int) -> None:
        seg = self.ids[self.did(line_uid)]
        uid = path[pos]
        item = self.objs[uid]
        new_id = mint_dexpi_id(item["class"], uid)
        item.setdefault("dexpi_id", new_id)
        el = etree.Element("Object", id=new_id, type=f"Plant/Piping.{item['class']}")
        if item.get("tag"):
            set_string(el, "PipingComponentNumber", item["tag"])
        nodes = etree.SubElement(el, "Components", property="Nodes")
        n1 = etree.SubElement(nodes, "Object", id=f"{new_id}_Node1", type="Plant/Piping.PipingNode")
        n2 = etree.SubElement(nodes, "Object", id=f"{new_id}_Node2", type="Plant/Piping.PipingNode")
        items_c = seg.find("Components[@property='Items']")
        if items_c is None:
            items_c = etree.SubElement(seg, "Components", property="Items")
        items_c.append(el)
        # split the pipe that runs from the previous item to the next one
        prev_id = self.did(path[pos - 1]) if pos > 0 else (refs(seg, "SourceItem") or [None])[0]
        pipes = components(seg, "Connections")
        pipe = next((p for p in pipes if (refs(p, "SourceItem") or [None])[0] == prev_id), pipes[0])
        tail = copy.deepcopy(pipe)
        tail.set("id", f"{new_id}_Pipe")
        _set_ref(pipe, "TargetItem", new_id)
        _set_ref(pipe, "TargetNode", n1.get("id"))
        _set_ref(tail, "SourceItem", new_id)
        _set_ref(tail, "SourceNode", n2.get("id"))
        pipe.addnext(tail)
        self.ids = index_ids(self.root)
        self._draw(item, new_id, (n1.get("id"), n2.get("id")))

    def _draw(self, item: dict, represents: str, node_ids: tuple[str, ...] = ()) -> None:
        """Generated symbol for an object that has no graphics in the original file."""
        from .geometry import read_sheet
        from .graphics.emit import ensure_shape, representation
        from .graphics.symbols import place_symbol

        geo = read_sheet(self.root)
        extent = (geo.min_x, geo.min_y, geo.max_x, geo.max_y)
        mm = (geo.max_x - geo.min_x, geo.max_y - geo.min_y)
        placement = place_symbol(item["class"], item["position"]["bbox"], item["kind"], item.get("location"), mm)
        catalogue = next(o for o in self.root.iter("Object") if o.get("type") == "Core/Diagram.ShapeCatalogue")
        tpl = next(iter(self.root.iter("Data")), None)
        tpl = next((d for d in self.root.iter("Data") if d.get("property") == "Stroke"), None)
        shape_id = ensure_shape(catalogue, placement, tpl)
        dia = next(o for o in self.root.iter("Object") if o.get("type") == "Core/Diagram.Diagram")
        groups = dia.find("Components[@property='Groups']")
        groups.append(representation(represents, shape_id, placement, extent, node_ids))


def _set_ref(obj, prop: str, target: str) -> None:
    e = obj.find(f"References[@property='{prop}']")
    if e is None:
        e = etree.SubElement(obj, "References", property=prop)
    e.set("objects", f"#{target}")
