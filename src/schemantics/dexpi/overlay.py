"""Plant sheet + original DEXPI file -> DEXPI 2.0.1 export (the overlay, spec §2).

Re-project the original as a baseline (uids matched by dexpi_id), diff it against the current sheet, apply each
change to a copy of the original, validate, return the bytes. Unchanged objects stay byte-identical.
"""

from __future__ import annotations

import re

import copy
from dataclasses import dataclass, field

from lxml import etree

from schemantics._vendor.pidkg.validate import validate_bytes

from ..model.diff import diff_plants
from ..model.line_numbers import without_parsed
from ..model.plant import Plant
from .classes import component_number_property
from .ids import mint_dexpi_id
from .project import project
from .remove import remove_from_pipe
from .signals import add_signal, remove_signal
from .xml import components, index_ids, parse, refs, set_multilanguage, set_reference, set_string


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
    sheet = without_parsed(sheet)  # read from line numbers by us, not said by the file
    baseline = project(source, drawing_number=sheet["sheet"]["drawing_number"], existing=sheet)
    baseline["sheet"] = sheet["sheet"]  # title-block data lives in plant.yaml; only drawn objects are overlaid
    kept = _keep_breaks(baseline, sheet)
    d = diff_plants(_single(baseline), _single(sheet))
    if not (any(d["added"].values()) or any(d["removed"].values()) or d["changed"]):
        return ExportResult(source, kept)
    root = parse(source)
    ov = _Overlay(root, sheet, baseline)
    ov.apply(d)
    xml = etree.tostring(root, encoding="utf-8")
    result = validate_bytes(xml)
    if not result.ok:
        raise ExportInvalid([*result.xsd_errors, *result.model_errors])
    return ExportResult(xml, kept + ov.report)


def _keep_breaks(baseline: dict, sheet: dict) -> list[str]:
    """Spec breaks in the file that the plant doesn't have stay in the file: a plant imported before they were read
    never had them, so their absence doesn't mean someone removed them. Returns report lines."""
    here = {i["uid"] for i in sheet["items"]}
    gone = {i["uid"] for i in baseline["items"] if i["class"] == "PropertyBreak"} - here
    baseline["items"] = [i for i in baseline["items"] if i["uid"] not in gone]
    for line in baseline["lines"]:
        line["path"] = [p for p in line["path"] if p not in gone]
    return [f"kept from the original file: {len(gone)} spec break(s) that this plant doesn't have"] if gone else []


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
        self.base = {o["uid"]: o for t in ("items", "lines", "signals") for o in baseline.get(t) or []}
        self.report: list[str] = []
        self.handled: set[str] = set()

    def did(self, uid: str) -> str:
        o = self.objs.get(uid) or self.base.get(uid)
        return o.get("dexpi_id") or mint_dexpi_id(o.get("class", "Object"), uid)

    def apply(self, d: dict) -> None:
        added_items = {a["uid"] for a in d["added"]["items"]}
        removed_items = {r["uid"] for r in d["removed"]["items"]}
        for ch in d["changed"]:
            if ch["type"] == "line":
                fields = dict(ch["fields"])
                if "path" in fields:
                    old, new = fields.pop("path")
                    for pos, uid in enumerate(new):
                        if uid in added_items and uid not in old:
                            self._insert_component(ch["uid"], new, pos)
                            self.handled.add(uid)
                left = self._line_data(ch["uid"], fields)
                if left:
                    self._not_written(ch["uid"], left)
            elif ch["type"] == "item":
                fields = dict(ch["fields"])
                if "tag" in fields:
                    self._retag(ch["uid"], fields.pop("tag")[1])
                if "position" in fields:
                    fields.pop("position")
                    self._redraw(ch["uid"])
                left = self._item_data(ch["uid"], fields)
                if left:
                    self._not_written(ch["uid"], left)
            elif ch["type"] == "signal":
                self._signal_fields_not_kept(self.objs[ch["uid"]], set(ch["fields"]))
            else:
                fields = dict(ch["fields"])
                if ch["type"] == "loop" and "members" in fields:
                    old, new = fields["members"]
                    if new == [m for m in old if m["uid"] not in removed_items]:
                        fields.pop("members")  # a removed item leaves its loop in the file too
                self._not_written(ch["uid"], fields)
        for a in d["added"]["items"]:
            if a["uid"] not in self.handled:
                item = self.objs[a["uid"]]
                if item["kind"] in ("equipment", "instrument"):
                    self._add_standalone(item)
                else:
                    self.report.append(f"not exported yet: added item {item.get('tag') or a['uid']} (not on a line)")
        # signals first: a signal that ended on a removed valve also goes with the valve
        for kind in sorted(d["removed"], key=lambda k: k != "signals"):
            for r in d["removed"][kind]:
                base = self.base.get(r["uid"]) or {}
                if kind == "items" and base.get("kind") == "piping_component":
                    self._remove_component(r["uid"])
                elif kind == "signals" and base.get("dexpi_id") and remove_signal(self.root, base["dexpi_id"]):
                    pass
                else:
                    self.report.append(f"not exported yet: removed {kind[:-1]} {base.get('tag') or r['uid']}")
        for a in d["added"]["signals"]:
            self._add_signal(self.objs[a["uid"]])
        for kind in ("lines", "loops", "connectors", "boundaries"):
            for a in d["added"][kind]:
                self.report.append(f"not exported yet: added {kind[:-1]} {a['uid']}")

    def _retag(self, uid: str, tag: str | None) -> None:
        obj = self.ids.get(self.did(uid))
        item = self.objs[uid]
        if obj is None:
            return
        if item["kind"] == "instrument":
            letters, number = _split_instrument_tag(tag or "")
            set_string(obj, "ProcessInstrumentationFunctionCategory", letters[:1])
            set_string(obj, "ProcessInstrumentationFunctions", letters[1:])
            set_string(obj, "ProcessInstrumentationFunctionNumber", number)
            return
        prop = "TagName" if item["kind"] == "equipment" else component_number_property(item["class"])
        if prop:
            set_string(obj, prop, tag or "")

    # DEXPI 2.0.1 has no place for these: say so instead of dropping them silently
    NOT_IN_DEXPI = {"fail_position", "normal_position", "actuator", "size"}

    def _not_written(self, uid: str, fields) -> None:
        o = self.objs.get(uid) or self.base.get(uid) or {}
        name = o.get("tag") or o.get("line_number") or o.get("class") or uid
        for f in sorted(fields):
            why = "DEXPI 2.0.1 has no property for it" if f in self.NOT_IN_DEXPI else "not exported yet"
            self.report.append(f"{name}: {f} not written ({why})")

    def _item_data(self, uid: str, fields: dict) -> list[str]:
        """Write name and location; return the fields DEXPI cannot carry."""
        obj = self.ids.get(self.did(uid))
        item = self.objs[uid]
        left = []
        for key, (_, new) in fields.items():
            if obj is not None and key == "name" and item["kind"] == "equipment":
                set_multilanguage(obj, "EquipmentDescription", new or "")
            elif (
                obj is not None
                and key == "name"
                and item["kind"] == "piping_component"
                and _has_prop(item["class"], "PipingComponentName")
            ):
                set_string(obj, "PipingComponentName", new or "")
            elif obj is not None and key == "location" and item["kind"] == "instrument":
                set_reference(
                    obj, "Location", f"Plant/Enumerations.LocationClassification.{LOCATION_LITERAL.get(new, 'Field')}"
                )
            else:
                left.append(key)
        return left

    def _line_data(self, uid: str, fields: dict) -> list[str]:
        """Line data lives on the segment (size, service, spec) and its piping system (line number)."""
        seg = self.ids.get(self.did(uid))
        left = []
        for key, (_, new) in fields.items():
            prop = {"size": "NominalDiameterRepresentation", "service": "FluidCode", "spec": "PipingClassCode"}.get(key)
            if seg is not None and prop:
                set_string(seg, prop, new or "")
            elif seg is not None and key == "line_number":
                set_string(seg.getparent().getparent(), "LineNumber", new or "")
            else:
                left.append(key)
        return left

    def _add_signal(self, sig: dict) -> None:
        from .geometry import read_sheet

        src, tgt = self.objs.get(sig["from"]), self.objs.get(sig["to"])
        name = f"signal {(src or {}).get('tag') or sig['from']} → {(tgt or {}).get('tag') or sig['to']}"
        if not src or not tgt:
            self.report.append(f"{name}: not written (an end is not on this drawing)")
            return
        geo = read_sheet(self.root)
        why = add_signal(
            self.root,
            sig,
            src,
            tgt,
            self.did(src["uid"]),
            self.did(tgt["uid"]),
            (geo.min_x, geo.min_y, geo.max_x, geo.max_y),
        )
        if why:
            self.report.append(f"{name}: not written ({why})")
        else:
            self._signal_fields_not_kept(sig, {"purpose"})

    def _signal_fields_not_kept(self, sig: dict, fields: set[str]) -> None:
        src, tgt = self.objs.get(sig["from"]) or {}, self.objs.get(sig["to"]) or {}
        name = f"signal {src.get('tag') or sig['from']} → {tgt.get('tag') or sig['to']}"
        if "purpose" in fields and sig.get("purpose") not in ("control", "measurement"):
            self.report.append(f"{name}: purpose '{sig['purpose']}' not kept (DEXPI 2.0.1 has no property for it)")
        for f in sorted(fields - {"purpose"}):
            self.report.append(f"{name}: {f} not kept (DEXPI 2.0.1 has no property for it)")

    def _insert_component(self, line_uid: str, path: list[str], pos: int) -> None:
        seg = self.ids[self.did(line_uid)]
        uid = path[pos]
        item = self.objs[uid]
        new_id = mint_dexpi_id(item["class"], uid)
        item.setdefault("dexpi_id", new_id)
        el = etree.Element("Object", id=new_id, type=f"Plant/Piping.{item['class']}")
        number_prop = component_number_property(item["class"])
        if item.get("tag") and number_prop:
            set_string(el, number_prop, item["tag"])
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

    def _groups_for(self, did: str) -> list:
        return [
            g
            for g in self.root.iter("Object")
            if g.get("type") == "Core/Diagram.RepresentationGroup"
            and (g.find("References[@property='Represents']") is not None)
            and g.find("References[@property='Represents']").get("objects") == f"#{did}"
        ]

    def _redraw(self, uid: str) -> None:
        """Move an item's existing graphics (symbol, node positions, labels) by its position change."""
        from .geometry import read_sheet

        did = self.did(uid)
        groups = self._groups_for(did)
        if not groups:
            nodes = tuple(n.get("id") for n in components(self.ids[did], "Nodes")) if did in self.ids else ()
            self._draw(self.objs[uid], did, nodes)
            return
        geo = read_sheet(self.root)
        (a0, b0, a1, b1), (c0, d0, c1, d1) = self.base[uid]["position"]["bbox"], self.objs[uid]["position"]["bbox"]
        dx = ((c0 + c1) - (a0 + a1)) / 2 * (geo.max_x - geo.min_x)
        dy = ((d0 + d1) - (b0 + b1)) / 2 * (geo.max_y - geo.min_y)  # DEXPI y points down, like normalized y
        for g in groups:
            for agg in g.iter("AggregatedDataValue"):
                if agg.get("type") != "Core/Diagram.Point":
                    continue
                for prop, delta in (("X", dx), ("Y", dy)):
                    v = agg.find(f"Data[@property='{prop}']/Double")
                    if v is not None:
                        v.text = repr(float(v.text) + delta)

    def _add_standalone(self, item: dict) -> None:
        new_id = mint_dexpi_id(item["class"], item["uid"])
        item.setdefault("dexpi_id", new_id)
        pm = next(o for o in self.root.iter("Object") if o.get("type") == "Plant/PlantModel")
        if item["kind"] == "equipment":
            holder = _components(pm, "TaggedPlantItems")
            el = etree.SubElement(holder, "Object", id=new_id, type=f"Plant/ProcessEquipment.{item['class']}")
            if item.get("tag"):
                set_string(el, "TagName", item["tag"])
        else:
            import re

            from ..model.plant import normalize_tag

            holder = _components(pm, "ProcessInstrumentationFunctions")
            el = etree.SubElement(
                holder, "Object", id=new_id, type="Plant/Instrumentation.ProcessInstrumentationFunction"
            )
            m = re.match(r"^([A-Z])([A-Z]*)-?(.*)$", normalize_tag(item.get("tag") or "X"))
            if m:
                set_string(el, "ProcessInstrumentationFunctionCategory", m.group(1))
                if m.group(2):
                    set_string(el, "ProcessInstrumentationFunctions", m.group(2))
                if m.group(3):
                    set_string(el, "ProcessInstrumentationFunctionNumber", m.group(3))
        self.ids = index_ids(self.root)
        self._draw(item, new_id)

    def _remove_component(self, uid: str) -> None:
        did = self.did(uid)
        if did not in self.ids:
            return
        if not remove_from_pipe(self.root, did):
            name = self.base[uid].get("tag") or self.base[uid]["class"]
            self.report.append(f"{name}: removed, but the pipe through its place could not be drawn")
        self.ids = index_ids(self.root)

    def _draw(self, item: dict, represents: str, node_ids: tuple[str, ...] = ()) -> None:
        """Generated symbol for an object that has no graphics in the original file."""
        from .geometry import read_sheet
        from .graphics.emit import ensure_shape, instrument_label, representation
        from .graphics.symbols import place_symbol

        geo = read_sheet(self.root)
        extent = (geo.min_x, geo.min_y, geo.max_x, geo.max_y)
        mm = (geo.max_x - geo.min_x, geo.max_y - geo.min_y)
        placement = place_symbol(
            item["class"],
            item["position"]["bbox"],
            item["kind"],
            item.get("location"),
            mm,
            item["position"].get("rotation", 0),
        )
        catalogue = next(o for o in self.root.iter("Object") if o.get("type") == "Core/Diagram.ShapeCatalogue")
        tpl = next((d for d in self.root.iter("Data") if d.get("property") == "Stroke"), None)
        shape_id = ensure_shape(catalogue, placement, tpl)
        dia = next(o for o in self.root.iter("Object") if o.get("type") == "Core/Diagram.Diagram")
        groups = dia.find("Components[@property='Groups']")
        texts = []
        if item["kind"] == "instrument" and item.get("tag"):
            letters, number = _split_instrument_tag(item["tag"])
            texts = instrument_label(represents, letters, number, placement, extent)
        groups.append(representation(represents, shape_id, placement, extent, node_ids, texts))


LOCATION_LITERAL = {"field": "Field", "control-room": "CentralLocation", "local-panel": "ControlPanel"}


def _split_instrument_tag(tag: str) -> tuple[str, str]:
    """'PI-4712.09' -> ('PI', '4712.09')."""
    m = re.match(r"^\s*([A-Za-z]+)[\s_-]*(.*)$", tag)
    return (m.group(1).upper(), m.group(2).strip()) if m else ("", tag)


def _has_prop(cls: str, prop: str) -> bool:
    from .classes import metamodel, qualified

    q = qualified(cls)
    return bool(q) and prop in metamodel().props(q)


def _components(parent, prop: str):
    c = parent.find(f"Components[@property='{prop}']")
    return c if c is not None else etree.SubElement(parent, "Components", property=prop)


def _set_ref(obj, prop: str, target: str) -> None:
    e = obj.find(f"References[@property='{prop}']")
    if e is None:
        e = etree.SubElement(obj, "References", property=prop)
    e.set("objects", f"#{target}")
