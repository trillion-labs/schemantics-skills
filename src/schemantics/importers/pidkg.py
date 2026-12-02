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


def _local_only(extraction: dict) -> set[str]:
    """Ids that only make sense on this page: lines, connectors, boundaries, untagged items."""
    out = {x["id"] for sec in ("lines", "off_page_connectors", "boundaries") for x in extraction.get(sec) or []}
    out |= {
        e["id"]
        for sec in ("equipment", "components", "instruments")
        for e in extraction.get(sec) or []
        if not e.get("tag")
    }
    return out


def _classes(graph: dict, page: int) -> dict[str, str]:
    out = {}
    for n in graph.get("nodes") or []:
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


def from_pidkg(graph: dict, extraction: dict, *, drawing_rel: str, shared: dict[str, str] | None = None) -> dict:
    """`shared` links sheets of one import: tagged items get one id across pages (pid-to-kg merges by tag)."""
    page = extraction.get("page", 1)
    if not (extraction.get("equipment") or extraction.get("components") or extraction.get("instruments")):
        raise ImportEmpty(f"Sheet {page} has no readable items")
    classes = _classes(graph, page)
    shared = {} if shared is None else shared
    defs = {e["id"]: e for sec in ("equipment", "components", "instruments") for e in extraction.get(sec) or []}
    uid: dict[str, str] = {}

    def u(local: str) -> str:
        if local not in uid:
            obj = defs.get(local)
            tag = obj.get("tag") if obj else (local if local not in _local_only(extraction) else None)
            uid[local] = shared.setdefault(f"tag:{tag_key(tag)}", new_uid()) if tag else new_uid()
        return uid[local]

    def prov(obj):
        p = {"source": "claude-vision"}
        if obj.get("confidence") is not None:
            p["confidence"] = obj["confidence"]
        return p

    inline = {p for ln in extraction.get("lines") or [] for p in ln.get("path") or []}
    items: list[dict] = []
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
    for e in extraction.get("instruments") or []:
        cls = "InlineMeasuringElement" if e["id"] in inline else "ProcessInstrumentationFunction"
        it = {
            "uid": u(e["id"]),
            "kind": "instrument",
            "class": cls,
            "tag": e.get("tag") or e.get("function"),
            "location": LOCATION.get((e.get("location") or "field").lower(), "field"),
            "position": {"bbox": _box(e["bbox"])} if e.get("bbox") else {"bbox": [0, 0, 0.004, 0.004]},
            "provenance": prov(e),
        }
        items.append(it)
    by_local = {e["id"]: e for s in ("equipment", "components", "instruments") for e in extraction.get(s) or []}
    for e in extraction.get("equipment") or []:
        if e.get("part_of"):
            next(i for i in items if i["uid"] == uid[e["id"]])["part_of"] = u(e["part_of"])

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

    def ref(r) -> dict:
        if isinstance(r, dict):
            out = {"line": u(r["line"])}
            if r.get("after"):
                out["after"] = u(r["after"])
            return out
        if r in connector_ids:
            return {"connector": u(r)}
        if r in boundary_ids:
            return {"boundary": u(r)}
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
            "from": ref(ln["from"]),
            "to": ref(ln["to"]),
            "path": [u(p) for p in ln.get("path") or []],
            "flow_direction": ln.get("flow_direction", "shown"),
            "provenance": prov(ln),
        }
        for key in ("line_number", "size", "service"):
            if ln.get(key):
                out[key] = ln[key]
        if ln.get("route"):
            out["route"] = ln["route"]
        lines.append(out)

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
        if s["from"] in by_local and s["to"] in by_local
    ]

    sh = extraction.get("sheet") or {}
    kind = "pdf" if drawing_rel.lower().endswith(".pdf") else "scan"
    sheet = {
        "uid": new_uid(),
        "drawing_number": sh.get("drawing_number") or f"SHEET-{page}",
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
    return {
        "schema_version": 1,
        "sheet": sheet,
        "items": items,
        "lines": lines,
        "signals": signals,
        "loops": [],
        "connectors": connectors,
        "boundaries": boundaries,
    }
