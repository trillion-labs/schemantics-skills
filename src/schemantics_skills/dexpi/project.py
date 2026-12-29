"""DEXPI 2.0.1 native XML -> one plant.yaml sheet (the projection, spec §2)."""

from __future__ import annotations

import datetime as dt
import re

from ..model.ulid import new_uid
from ..strings import say
from .classes import is_a, on_pipe
from .geometry import owner_bboxes, read_sheet
from .xml import components, data_str, index_ids, local, package, parse, refs

LOCATION = {"Field": "field", "CentralLocation": "control-room", "ControlPanel": "local-panel"}
MIN_BOX = 0.004


class WrongDexpiVersion(ValueError):
    pass


BREAKS = ("PipingClassBreak", "NominalDiameterBreak", "InsulationBreak", "CompositionBreak")


def check_version(root) -> None:
    if root.tag != "Model":
        found = "1.x" if root.tag == "PlantModel" else "unknown"
        raise WrongDexpiVersion(f"This file is DEXPI {found}; only 2.0.1 is supported for now.")
    sources = [i.get("source") or "" for i in root.findall("Import")]
    m = next((re.search(r"/models/([\d.]+)/Plant\.xml", s) for s in sources if "Plant.xml" in s), None)
    found = m.group(1) if m else "unknown"
    if found != "2.0.1":
        raise WrongDexpiVersion(f"This file is DEXPI {found}; only 2.0.1 is supported for now.")


class NotDrawable(ValueError):
    """A DEXPI file with nothing to show: it holds plant data without a drawing, or a drawing without plant items."""


def check_drawable(root) -> None:
    if not any(o.get("type") == "Plant/PlantModel" for o in root.iter("Object")):
        raise NotDrawable(say("no_plant_items"))
    if not any(o.get("type") == "Core/Diagram.Diagram" for o in root.iter("Object")) or not read_sheet(root).primitives:
        raise NotDrawable(say("no_drawing"))


class _Ids:
    """uid per dexpi_id, reusing an existing sheet's uids (spec gap 1)."""

    def __init__(self, existing: dict | None):
        self.known: dict[str, str] = {}
        if existing:
            for t in ("items", "lines", "signals", "loops", "connectors", "boundaries"):
                for o in existing.get(t) or []:
                    if o.get("dexpi_id"):
                        self.known[o["dexpi_id"]] = o["uid"]
                    for n in o.get("nozzles") or []:
                        if n.get("dexpi_id"):
                            self.known[n["dexpi_id"]] = n["uid"]
            self.sheet_uid = existing.get("sheet", {}).get("uid")
        else:
            self.sheet_uid = None

    def __call__(self, dexpi_id: str) -> str:
        if dexpi_id not in self.known:
            self.known[dexpi_id] = new_uid()
        return self.known[dexpi_id]


def _box(boxes: dict, *ids: str) -> list[float]:
    for i in ids:
        b = boxes.get(i)
        if b:
            x0, y0, x1, y1 = b
            if x1 - x0 < MIN_BOX:
                x0, x1 = x0 - MIN_BOX / 2, x1 + MIN_BOX / 2
            if y1 - y0 < MIN_BOX:
                y0, y1 = y0 - MIN_BOX / 2, y1 + MIN_BOX / 2
            return [round(max(0.0, x0), 5), round(max(0.0, y0), 5), round(min(1.0, x1), 5), round(min(1.0, y1), 5)]
    return [0.0, 0.0, MIN_BOX, MIN_BOX]


def _instrument_tag(pif) -> str:
    cat = data_str(pif, "ProcessInstrumentationFunctionCategory") or ""
    fn = data_str(pif, "ProcessInstrumentationFunctions") or ""
    num = data_str(pif, "ProcessInstrumentationFunctionNumber") or ""
    return f"{cat}{fn}-{num}" if num else f"{cat}{fn}"


def project(xml: bytes, *, drawing_number: str, existing: dict | None = None, source_file: str = "") -> dict:
    root = parse(xml)
    check_version(root)
    ids = index_ids(root)
    uid = _Ids(existing)
    boxes = owner_bboxes(read_sheet(root))
    prov = {"source": "dexpi-import", "dexpi_version": "2.0.1"}
    pm = next(o for o in root.iter("Object") if o.get("type") == "Plant/PlantModel")

    items: list[dict] = []
    nozzle_owner: dict[str, str] = {}

    # equipment
    for eq in components(pm, "TaggedPlantItems"):
        if not (
            package(eq.get("type")).startswith(("Plant/ProcessEquipment", "Plant/Equipment"))
            or is_a(local(eq.get("type")), "Plant/ProcessEquipment.ProcessEquipment")
        ):
            continue
        nozzles = []
        for nz in components(eq, "Nozzles"):
            nozzle_owner[nz.get("id")] = eq.get("id")
            nozzles.append(
                {"uid": uid(nz.get("id")), "name": data_str(nz, "SubTagName") or nz.get("id"), "dexpi_id": nz.get("id")}
            )
        item = {
            "uid": uid(eq.get("id")),
            "dexpi_id": eq.get("id"),
            "kind": "equipment",
            "class": local(eq.get("type")),
            "tag": data_str(eq, "TagName"),
            "position": {"bbox": _box(boxes, eq.get("id"))},
            "provenance": prov,
        }
        if nozzles:
            item["nozzles"] = nozzles
        items.append(item)

    # operated-valve tags and actuation links
    actuated: dict[str, tuple[str, str]] = {}  # valve id -> (actuating function id, system number)
    for af in root.iter("Object"):
        if af.get("type") != "Plant/Instrumentation.ActuatingFunction":
            continue
        for sys_id in refs(af, "Systems"):
            system = ids.get(sys_id)
            for ovr in system.iter("Object") if system is not None else []:
                if local(ovr.get("type")) == "OperatedValveReference":
                    for v in refs(ovr, "Valve"):
                        actuated[v] = (af.get("id"), data_str(system, "ActuatingSystemNumber") or "")

    # piping
    lines: list[dict] = []
    connectors: list[dict] = []
    boundaries: list[dict] = []
    segments = [s for s in root.iter("Object") if s.get("type") == "Plant/Piping.PipingNetworkSegment"]
    item_segment = {i.get("id"): s.get("id") for s in segments for i in components(s, "Items")}

    def component_item(c) -> dict:
        cid = c.get("id")
        attrs = {k: v for k in ("PipingComponentName", "PipingClassCode", "FluidCode") if (v := data_str(c, k))}
        breaks = [p for p in BREAKS if data_str(c, p) == p]  # which properties a break marker is for
        if breaks:
            attrs["breaks"] = ", ".join(breaks)
        tag = (
            actuated[cid][1]
            if cid in actuated
            else (data_str(c, "PositionNumber") or data_str(c, "PipingComponentNumber"))
        )
        out = {
            "uid": uid(cid),
            "dexpi_id": cid,
            "kind": "piping_component",
            "class": local(c.get("type")),
            "tag": tag,
            "position": {"bbox": _box(boxes, cid)},
            "provenance": prov,
        }
        if attrs:
            out["attributes"] = attrs
        if cid in actuated:
            out["actuator"] = "pneumatic"
        return out

    def end_ref(ref_ids: list[str], seg, side: str) -> dict:
        if not ref_ids:
            bid = f"{seg.get('id')}.{side}"
            boundaries.append(
                {
                    "uid": uid(bid),
                    "dexpi_id": bid,
                    "name": "open end",
                    "direction": "source" if side == "SourceEnd" else "sink",
                }
            )
            return {"boundary": uid(bid)}
        rid = ref_ids[0]
        obj = ids.get(rid)
        t = local(obj.get("type")) if obj is not None else ""
        if rid in nozzle_owner:
            return {"item": uid(nozzle_owner[rid]), "nozzle": uid(rid)}
        if t.endswith("OffPageConnector"):
            return {"connector": uid(rid)}
        other = item_segment.get(rid)
        if t == "PipeTee" and other and other != seg.get("id"):
            return {"line": uid(other), "after": uid(rid)}
        return {"item": uid(rid)}

    for seg in segments:
        system = seg.getparent().getparent()
        seg_items = {i.get("id"): i for i in components(seg, "Items")}
        for cid, c in seg_items.items():
            t = local(c.get("type"))
            if t.endswith("OffPageConnector"):
                connectors.append(
                    {
                        "uid": uid(cid),
                        "dexpi_id": cid,
                        "direction": "in" if t.startswith("FlowIn") else "out",
                        "other_sheet": data_str(c, "DrawingReference") or "unknown",
                        "position": {"bbox": _box(boxes, cid)},
                    }
                )
            elif on_pipe(t):
                items.append(component_item(c))
        # path order: follow pipes from the segment's source
        pipes = components(seg, "Connections")
        nxt = {}
        for p in pipes:
            s, tg = refs(p, "SourceItem"), refs(p, "TargetItem")
            nxt[s[0] if s else None] = tg[0] if tg else None
        order, cur, seen = [], (refs(seg, "SourceItem") or [None])[0], set()
        while cur in nxt and cur not in seen:
            seen.add(cur)
            cur = nxt[cur]
            if cur is not None:
                order.append(cur)
        order += [i for i in seg_items if i not in order and i != (refs(seg, "SourceItem") or [None])[0]]
        path = [uid(i) for i in order if i in seg_items and on_pipe(local(seg_items[i].get("type")))]
        line = {
            "uid": uid(seg.get("id")),
            "dexpi_id": seg.get("id"),
            "from": end_ref(refs(seg, "SourceItem"), seg, "SourceEnd"),
            "to": end_ref(refs(seg, "TargetItem"), seg, "TargetEnd"),
            "path": path,
            "flow_direction": "shown",
            "provenance": prov,
        }
        if pipes and all(local(p.get("type")) == "DirectPipingConnection" for p in pipes):
            line["connection"] = "direct"  # no pipe drawn: e.g. a valve flanged onto a nozzle
            ends = (line["from"], line["to"])
            line["path"] = [p for p in line["path"] if {"item": p} not in ends]
        num = data_str(system, "LineNumber")
        if num:
            line["line_number"] = num
        for key, prop in (
            ("size", "NominalDiameterRepresentation"),
            ("service", "FluidCode"),
            ("spec", "PipingClassCode"),
        ):
            v = data_str(seg, prop) or data_str(system, prop)
            if v:
                line[key] = v
        lines.append(line)

    # instrumentation
    signals: list[dict] = []
    pif_ids = []
    for pif in components(pm, "ProcessInstrumentationFunctions"):
        pid = pif.get("id")
        pif_ids.append(pid)
        items.append(
            {
                "uid": uid(pid),
                "dexpi_id": pid,
                "kind": "instrument",
                "class": local(pif.get("type")),
                "tag": _instrument_tag(pif),
                "location": LOCATION.get(data_str(pif, "Location") or "", "field"),
                "position": {"bbox": _box(boxes, pid)},
                "provenance": prov,
            }
        )
        for psgf in components(pif, "ProcessSignalGeneratingFunctions"):
            sid = psgf.get("id")
            sense = refs(psgf, "SensingLocation")
            measures = None
            if sense:
                target = nozzle_owner.get(sense[0], sense[0])
                measures = {"item": uid(target)}
            it = {
                "uid": uid(sid),
                "dexpi_id": sid,
                "kind": "instrument",
                "class": local(psgf.get("type")),
                "tag": data_str(psgf, "ProcessSignalGeneratingFunctionNumber"),
                "location": "field",
                "position": {"bbox": _box(boxes, sid, sense[0] if sense else "", pid)},
                "provenance": prov,
            }
            if measures:
                it["measures"] = measures
            items.append(it)
        for scf in components(pif, "SignalConveyingFunctions"):
            src, tgt = refs(scf, "Source"), refs(scf, "Target")
            if not (src and tgt):
                continue
            t = local(scf.get("type"))
            if t == "MeasuringLineFunction":
                signals.append(
                    {
                        "uid": uid(scf.get("id")),
                        "dexpi_id": scf.get("id"),
                        "from": uid(src[0]),
                        "to": uid(tgt[0]),
                        "type": "unknown",
                        "purpose": "measurement",
                        "provenance": prov,
                    }
                )
            elif (
                ids.get(tgt[0]) is not None
                and ids[tgt[0]].get("type") == "Plant/Instrumentation.ProcessInstrumentationFunction"
            ):
                signals.append(  # instrument to instrument
                    {
                        "uid": uid(scf.get("id")),
                        "dexpi_id": scf.get("id"),
                        "from": uid(src[0]),
                        "to": uid(tgt[0]),
                        "type": "unknown",
                        "purpose": "control",
                        "provenance": prov,
                    }
                )
            else:
                valve = next((v for v, (af, _) in actuated.items() if af == tgt[0]), None)
                if valve:
                    signals.append(
                        {
                            "uid": uid(scf.get("id")),
                            "dexpi_id": scf.get("id"),
                            "from": uid(src[0]),
                            "to": uid(valve),
                            "type": "unknown",
                            "purpose": "control",
                            "provenance": prov,
                        }
                    )

    loops = []
    for lf in components(pm, "InstrumentationLoopFunctions"):
        number = data_str(lf, "InstrumentationLoopFunctionNumber") or str(len(loops) + 1)
        lid = lf.get("id") or f"InstrumentationLoopFunction-{number}"
        members, has_final = [], False
        for pid in refs(lf, "ProcessInstrumentationFunctions"):
            pif = ids[pid]
            fn = data_str(pif, "ProcessInstrumentationFunctions") or ""
            role = "controller" if "C" in fn else "switch" if "S" in fn else "readout"
            members.append({"uid": uid(pid), "role": role})
            for s in signals:
                if s["to"] == uid(pid) and s["purpose"] == "measurement":
                    members.append({"uid": s["from"], "role": "sensor"})
                if s["from"] == uid(pid) and s["purpose"] == "control":
                    members.append({"uid": s["to"], "role": "final-element"})
                    has_final = True
        loops.append(
            {
                "uid": uid(lid),
                "dexpi_id": lid,
                "name": f"L-{number}",
                "kind": "control" if has_final else "monitoring",
                "members": members,
            }
        )

    dia = next(o for o in root.iter("Object") if o.get("type") == "Core/Diagram.Diagram")
    revisions = (existing or {}).get("sheet", {}).get("revisions") or [
        {"rev": "0", "date": dt.date.today().isoformat(), "status": "as-built", "description": "Imported from DEXPI"}
    ]
    sheet = {
        "uid": uid.sheet_uid or new_uid(),
        "drawing_number": drawing_number,
        "revisions": revisions,
        "source": {"kind": "dexpi", "file": source_file, "dexpi_version": "2.0.1"},
    }
    title = data_str(dia, "Name")
    if title:
        sheet["title"] = title
    return {
        "schema_version": 1,
        "sheet": sheet,
        "items": items,
        "lines": lines,
        "signals": signals,
        "loops": loops,
        "connectors": connectors,
        "boundaries": boundaries,
    }
