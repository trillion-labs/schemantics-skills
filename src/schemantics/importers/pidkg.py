"""pid-to-kg output (graph.json + one page's extraction) -> one plant.yaml sheet.

Only what is drawn is kept: pid-to-kg's derived loops and TRIPS/ACTUATES edges are dropped (spec §3, R8).
"""

from __future__ import annotations

import datetime as dt

from ..dexpi.classes import class_kind_ok
from ..model.plant import tag_key
from ..model.ulid import new_uid

LOCATION = {
    "field": "field",
    "dcs": "dcs",
    "plc": "plc",
    "sis": "sis",
    "scada": "dcs",
    "local_panel": "local-panel",
    "local-panel": "local-panel",
    "panel": "local-panel",
    "control_room": "control-room",
    "control-room": "control-room",
}
SIGNAL_TYPES = {"electrical", "pneumatic", "hydraulic", "software", "capillary", "mechanical"}
PURPOSES = {"measurement", "control", "trip", "alarm", "status"}


class ImportEmpty(ValueError):
    pass


def _classes(graph: dict | None, page: int, extraction: dict | None = None) -> dict[str, str]:
    """DEXPI class per local id: from our class map (reader/ontology), or from a pid-to-kg graph when one is given."""
    from ..reader.ontology import COMPONENT_DEXPI, EQUIPMENT_DEXPI

    out = {}
    for section, table in (("equipment", EQUIPMENT_DEXPI), ("components", COMPONENT_DEXPI)):
        for e in (extraction or {}).get(section) or []:
            if e.get("kind") in table:
                out[e["id"]] = table[e["kind"]]
    for n in (graph or {}).get("nodes") or []:
        for p in n.get("provenance") or []:
            if p.get("page") == page and p.get("local_id") and n.get("dexpi_class"):
                out[p["local_id"]] = n["dexpi_class"]
    return out


def _box(b) -> list[float]:
    x0, y0, x1, y1 = b
    if x1 <= x0:
        x1 = x0 + 0.004
    if y1 <= y0:
        y1 = y0 + 0.004
    return [round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5)]


def _merge_drawn_twice(items: list[tuple[str, dict]], uid: dict[str, str]) -> list[dict]:
    """The same tag printed twice on one sheet.

    Shown in two places (a field transmitter and its shared display in the control system, both PT-012): one
    item, so the repeat becomes an extra drawn position (`also_at`) and references to it point at the item.
    Shown in the same place (duplex pumps, both discharge gauges PI-0502): two physical items. A tag names one
    item on a drawing (rule R9), so the repeat keeps what is printed as its name and no tag is invented."""
    first: dict[tuple, dict] = {}
    kept: list[dict] = []
    for local, it in items:
        key = (
            (it.get("part_of"), tag_key(it["tag"]))
            if it.get("tag") and it["kind"] in ("equipment", "instrument")
            else None
        )
        original = first.get(key) if key else None
        if original is None:
            if key:
                first[key] = it
            kept.append(it)
        elif it.get("location") and original.get("location") and it["location"] != original["location"]:
            original.setdefault("also_at", []).append({"bbox": it["position"]["bbox"], "note": it["location"]})
            uid[local] = original["uid"]
        else:
            where = f", {it['location']}" if it.get("location") else ""
            it["name"] = it.get("name") or f"{it['tag']} (drawn again{where})"
            it["tag"] = None
            kept.append(it)
    return kept


TRACE_NEAR = 0.015  # of the page: an item this close to a traced line is on it


def _to_segment(px: float, py: float, a, b) -> float:
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5


def _marked_area(bbox: list[float], areas: list[dict]) -> dict | None:
    """The marked area an item is in: the smallest box, circle or highlight containing its middle, else the nearest
    traced line within TRACE_NEAR of it, else None."""
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    shapes = [a for a in areas if a.get("shape", "box") != "polyline"]
    inside = [a for a in shapes if a["bbox"][0] <= cx <= a["bbox"][2] and a["bbox"][1] <= cy <= a["bbox"][3]]
    if inside:
        return min(inside, key=lambda a: (a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1]))
    near = [
        (min(_to_segment(cx, cy, p, q) for p, q in zip(a["points"], a["points"][1:])), k)
        for k, a in enumerate(areas)
        if a.get("shape") == "polyline" and len(a.get("points") or []) >= 2
    ]
    best = min(near, default=None)
    return areas[best[1]] if best and best[0] <= TRACE_NEAR else None


def from_pidkg(
    graph: dict | None,
    extraction: dict,
    *,
    drawing_rel: str,
    routes: dict[str, list] | None = None,
    default_number: str | None = None,
    markups: list[dict] | None = None,
) -> dict:
    """One page -> one sheet. Every sheet has its own ids; a pipe that runs to an item drawn on another sheet ends
    at a boundary named after that item (review I2: one id on two sheets breaks rule 1).

    routes: line id -> corner points, for routes kept beside the page file (pid-to-kg's page schema has no route).
    default_number: drawing number for a sheet with no title block (a crop or a bare scan).
    markups: coloured areas marked on the page (pages/page_NN/markups.json); an item inside one gets its subsystem."""
    page = extraction.get("page", 1)
    if not (extraction.get("equipment") or extraction.get("components") or extraction.get("instruments")):
        raise ImportEmpty(f"Sheet {page} has no readable items")
    classes = _classes(graph, page, extraction)
    routes = {**(routes or {}), **{ln["id"]: ln["route"] for ln in extraction.get("lines") or [] if ln.get("route")}}
    uid: dict[str, str] = {}

    def u(local: str) -> str:
        return uid.setdefault(local, new_uid())

    def prov(obj):
        p = {"source": "claude-vision"}
        if obj.get("confidence") is not None:
            p["confidence"] = obj["confidence"]
        return p

    inline = {p for ln in extraction.get("lines") or [] for p in ln.get("path") or []}
    items: list[dict] = []
    locals_: list[str] = []  # page id of each item, for merging items drawn twice
    for kind, section, fallback in (
        ("equipment", "equipment", "UnclassifiedEquipment"),
        ("piping_component", "components", "UnclassifiedPipingComponent"),
    ):
        for e in extraction.get(section) or []:
            cls = classes.get(e["id"], fallback)
            if not class_kind_ok(cls, kind):
                cls = fallback
            it = {
                "uid": u(e["id"]),
                "kind": kind,
                "class": cls,
                "tag": e.get("tag"),
                "position": {"bbox": _box(e["bbox"])} if e.get("bbox") else {"bbox": [0, 0, 0.004, 0.004]},
                "provenance": prov(e),
            }
            if e.get("name"):
                it["name"] = e["name"]
            if kind == "piping_component":
                for key in ("actuator", "fail_position", "normal_position", "size"):
                    if e.get(key):
                        it[key] = e[key]
            items.append(it)
            locals_.append(e["id"])
    for e in extraction.get("instruments") or []:
        cls = "InlineMeasuringElement" if e["id"] in inline else "ProcessInstrumentationFunction"
        it = {
            "uid": u(e["id"]),
            "kind": "instrument",
            "class": cls,
            "tag": e.get("tag"),
            "location": LOCATION.get((e.get("location") or "field").lower(), "field"),
            "position": {"bbox": _box(e["bbox"])} if e.get("bbox") else {"bbox": [0, 0, 0.004, 0.004]},
            "provenance": prov(e),
        }
        if not e.get("tag") and e.get("function"):
            it["name"] = e["function"]  # untagged bubble: its letters (LG, PA...) are a name, not a tag
        items.append(it)
        locals_.append(e["id"])
    by_local = {e["id"]: e for s in ("equipment", "components", "instruments") for e in extraction.get(s) or []}
    for e in extraction.get("equipment") or []:
        if e.get("part_of"):
            next(i for i in items if i["uid"] == uid[e["id"]])["part_of"] = u(e["part_of"])
    items = _merge_drawn_twice(list(zip(locals_, items)), uid)
    for it in items:
        area = _marked_area(it["position"]["bbox"], markups or [])
        if area:
            it["subsystem"] = {**({"label": area["label"]} if area.get("label") else {}), "colour": area["colour"]}

    connectors = [
        {
            "uid": u(c["id"]),
            "direction": c["direction"],
            "name": c.get("name") or "",
            "other_sheet": c.get("other_drawing") or "unknown",
            "other_item": c.get("other_item"),
            **({"line_number": c["line_number"]} if c.get("line_number") else {}),
            **({"position": {"bbox": _box(c["bbox"])}} if c.get("bbox") else {}),
        }
        for c in extraction.get("off_page_connectors") or []
    ]
    connector_ids = {c["id"] for c in extraction.get("off_page_connectors") or []}
    boundaries = [
        {
            "uid": u(b["id"]),
            "name": b.get("name") or b["id"],
            "direction": b["direction"],
            **({"position": {"bbox": _box(b["bbox"])}} if b.get("bbox") else {}),
        }
        for b in extraction.get("boundaries") or []
    ]
    boundary_ids = {b["id"] for b in extraction.get("boundaries") or []}
    here = set(by_local) | connector_ids | boundary_ids | {ln["id"] for ln in extraction.get("lines") or []}

    def ref(r, side: str = "from") -> dict:
        if isinstance(r, dict) and "item" in r:
            return ref(r["item"], side)
        if isinstance(r, dict):
            out = {"line": u(r["line"])}
            if r.get("after"):
                out["after"] = u(r["after"])
            return out
        if r in connector_ids:
            return {"connector": u(r)}
        if r in boundary_ids:
            return {"boundary": u(r)}
        if r not in here:  # drawn on another sheet
            key = f"elsewhere:{side}:{r}"
            if key not in uid:
                boundaries.append(
                    {"uid": u(key), "name": f"{r} (other sheet)", "direction": "source" if side == "from" else "sink"}
                )
            return {"boundary": u(key)}
        return {"item": u(r)}

    for e in extraction.get("instruments") or []:
        m = e.get("measures")
        if m:
            it = next(i for i in items if i["uid"] == uid[e["id"]])
            it["measures"] = (
                {"item": u(m["item"])}
                if "item" in m
                else {"line": u(m["line"]), **({"after": u(m["after"])} if m.get("after") else {})}
            )

    lines = []
    for ln in extraction.get("lines") or []:
        out = {
            "uid": u(ln["id"]),
            "from": ref(ln["from"], "from"),
            "to": ref(ln["to"], "to"),
            "path": [u(p) for p in ln.get("path") or []],
            "flow_direction": ln.get("flow_direction", "shown"),
            "provenance": prov(ln),
        }
        for key in ("line_number", "size", "service"):
            if ln.get(key):
                out[key] = ln[key]
        route = ln.get("route") or (routes or {}).get(ln["id"])
        if route:
            out["route"] = route
        lines.append(out)
    for e in extraction.get("components") or []:
        if e.get("mounted_on") and e["mounted_on"] in by_local:  # flanged straight onto equipment: no pipe drawn
            lines.append(
                {
                    "uid": new_uid(),
                    "from": {"item": u(e["mounted_on"])},
                    "to": {"item": u(e["id"])},
                    "path": [],
                    "flow_direction": "inferred",
                    "connection": "direct",
                    "provenance": prov(e),
                }
            )

    signals = [
        {
            "uid": new_uid(),
            "from": u(s["from"]),
            "to": u(s["to"]),
            "type": s.get("type") if s.get("type") in SIGNAL_TYPES else "unknown",
            "purpose": s.get("purpose") if s.get("purpose") in PURPOSES else "unknown",
            "provenance": prov(s),
        }
        for s in extraction.get("signals") or []
        if s["from"] in by_local
        and s["to"] in by_local
        and u(s["from"]) != u(s["to"])  # not between two drawings of one item
    ]

    sh = extraction.get("sheet") or {}
    kind = "pdf" if drawing_rel.lower().endswith(".pdf") else "scan"
    sheet = {
        "uid": new_uid(),
        "drawing_number": sh.get("drawing_number") or default_number or f"SHEET-{page}",
        "revisions": [
            {
                "rev": "0",
                "date": dt.date.today().isoformat(),
                "status": "as-built",
                "description": "Imported from drawing",
            }
        ],
        "source": {"kind": kind, "file": drawing_rel, "page": page},
    }
    if sh.get("title"):
        sheet["title"] = sh["title"]
    out = {
        "schema_version": 1,
        "sheet": sheet,
        "items": items,
        "lines": lines,
        "signals": signals,
        "loops": [],
        "connectors": connectors,
        "boundaries": boundaries,
    }
    annotations = [
        {
            "uid": new_uid(),
            "kind": a["kind"],
            **({"text": a["text"]} if a.get("text") else {}),
            "bbox": _box(a["bbox"]),
            **({"rotation": a["rotation"]} if a.get("rotation") else {}),
            # an id read on this page becomes its uid; anything else is kept as read, and Check flags it
            **({"attached_to": uid.get(a["attached_to"], a["attached_to"])} if a.get("attached_to") else {}),
            "provenance": prov(a),
        }
        for a in extraction.get("annotations") or []
    ]
    if annotations:
        out["annotations"] = annotations
    return out
