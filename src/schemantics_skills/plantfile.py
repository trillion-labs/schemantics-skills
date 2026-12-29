"""Schemantics plantfile/0.1 (the plant.yaml Schemantics reads and writes), built from DEXPI 2.0.1 XML.

plantfile/0.1 is the DEXPI plant model written out as YAML: every DEXPI object (equipment, nozzle, line, segment,
valve, instrument...) is an object, every Pipe is a connection from one object's port to another's. The rules
here reproduce what schemantics.ai exports for the same DEXPI file (tests/fixtures/plantfile/, byte-identical).
Rules the sample did not exercise (signal lines, actuating systems, numeric data) are best guesses, marked below.
"""

from __future__ import annotations

import hashlib
import json
import re

from .dexpi.xml import local, parse

SCHEMA = "plantfile/0.1"
PIPE = "Plant/Piping.Pipe"
NODES = "Nodes"


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-")


def _string(obj, prop: str) -> str | None:
    e = obj.find(f"Data[@property='{prop}']/String")
    return e.text if e is not None else None


def _category(cls: str, slot: str) -> str:
    name = local(cls)
    if cls == "Plant/ProcessEquipment.Nozzle":
        return "nozzle"
    if cls.startswith("Plant/ProcessEquipment."):
        return "equipment"
    if name == "PipingNetworkSystem":
        return "line"
    if name == "PipingNetworkSegment":
        return "segment"
    if cls.startswith("Plant/Piping.") and name.endswith("Valve"):
        return "valve"
    if cls.startswith("Plant/Piping."):
        return "piping_component"
    if name == "ProcessInstrumentationFunction":
        return "instrument"
    return _slug(name).lower() or "object"  # not seen in the sample


def _instrument_tag(obj) -> str | None:
    cat = _string(obj, "ProcessInstrumentationFunctionCategory") or ""
    fn = _string(obj, "ProcessInstrumentationFunctions") or ""
    num = _string(obj, "ProcessInstrumentationFunctionNumber")
    letters = cat + fn
    if not letters and not num:
        return None
    return f"{letters} {num}" if num else letters


def _properties(obj) -> dict:
    strings, enums, other = {}, {}, {}
    for d in obj.findall("Data"):
        prop = d.get("property")
        if (s := d.find("String")) is not None:
            strings[prop] = {"value": s.text or ""}
        elif (r := d.find("DataReference")) is not None:
            enums[prop] = {"value": r.get("data"), "type": "enum"}
        else:  # numbers, dates, quantities: not seen in the sample
            child = next(iter(d), None)
            if child is not None and child.text is not None:
                other[prop] = {"value": child.text, "type": local(child.tag).lower()}
    out = {k: strings[k] for k in sorted(strings)}
    out.update({k: enums[k] for k in sorted(enums)})
    out.update({k: other[k] for k in sorted(other)})
    return out


def to_plantfile(
    xml: bytes, *, doc_name: str, plant: dict, revision: dict, statuses: dict[str, str] | None = None
) -> dict:
    """DEXPI 2.0.1 XML -> plantfile/0.1 dict. `statuses` maps dexpi_id -> proposed|confirmed|rejected."""
    statuses = statuses or {}
    root = parse(xml)
    pm = next(o for o in root.iter("Object") if o.get("type") == "Plant/PlantModel")
    doc = {"id": "doc-1", "type": "dexpi", "name": doc_name, "sha256": hashlib.sha256(xml).hexdigest()}

    # pass 1: ids, tags and port numbers for every object, so references resolve in any order
    pid: dict[str, str] = {}  # dexpi id -> plantfile id
    tag_of: dict[str, str | None] = {}
    port_of: dict[str, tuple[str, int]] = {}  # node dexpi id -> (owner dexpi id, port number)
    order: list[tuple] = []  # (element, parent dexpi id, slot)
    used: set[str] = set()

    def tag_for(el, parent_did: str | None) -> str | None:
        cat = _category(el.get("type"), "")
        if cat == "equipment":
            return _string(el, "TagName")
        if cat == "nozzle":
            sub = _string(el, "SubTagName")
            ptag = tag_of.get(parent_did) if parent_did else None
            return f"{ptag}/{sub}" if ptag and sub else sub
        if cat == "line":
            return _string(el, "LineNumber")
        if cat == "instrument":
            return _instrument_tag(el)
        return None

    def id_for(el, tag: str | None) -> str:
        cls, did = el.get("type"), el.get("id")
        cat = _category(cls, "")
        prefix = {
            "equipment": "eq",
            "nozzle": "noz",
            "line": "line",
            "segment": "seg",
            "valve": "vlv",
            "piping_component": "pc",
            "instrument": "ins",
        }.get(cat, "obj")
        if cat == "valve":
            return f"vlv-{_slug(did)}"
        if cat in ("equipment", "nozzle", "line", "instrument") and tag:
            return f"{prefix}-{_slug(tag)}"
        return f"{prefix}-{_slug(did)}"

    def walk(parent_el, parent_did: str | None):
        for comp in parent_el.findall("Components"):
            slot = comp.get("property")
            if slot == NODES:
                for n, node in enumerate(comp.findall("Object"), start=1):
                    if node.get("id"):
                        port_of[node.get("id")] = (parent_did, n)
                continue
            for el in comp.findall("Object"):
                did = el.get("id")
                if not did:
                    continue
                tag_of[did] = tag_for(el, parent_did)
                want = id_for(el, tag_of[did]) if el.get("type") != PIPE else f"con-{_slug(did)}"
                n, pid[did] = 1, want
                while pid[did] in used:  # e.g. two lines with one line number; Schemantics's rule here is unknown
                    n += 1
                    pid[did] = f"{want}-{n}"
                used.add(pid[did])
                order.append((el, parent_did, slot))
                walk(el, did)

    walk(pm, None)

    def ref_value(target: str) -> str:
        if target in port_of:
            owner, n = port_of[target]
            return f"{pid.get(owner, owner)}#{n}"
        return pid.get(target, target)

    def end(el, item_prop: str, node_prop: str):
        item = el.find(f"References[@property='{item_prop}']")
        if item is None:
            return None
        owner = item.get("objects").split()[0].lstrip("#")
        node = el.find(f"References[@property='{node_prop}']")
        port = port_of.get(node.get("objects").split()[0].lstrip("#"), (None, 1))[1] if node is not None else 1
        return {"object": pid.get(owner, owner), "port": port}

    objects, connections = [], []
    for el, parent_did, slot in order:
        did, cls = el.get("id"), el.get("type")
        base = {
            "id": pid[did],
            "class": cls,
        }
        common_tail = {
            "status": statuses.get(did, "confirmed"),
            "source": {"doc": doc["id"]},
            "properties": _properties(el),
        }
        if cls == PIPE:
            connections.append(
                {
                    **base,
                    "kind": "piping",
                    "parent": pid.get(parent_did) if parent_did else None,
                    "slot": slot,
                    "dexpi_id": did,
                    "from": end(el, "SourceItem", "SourceNode"),
                    "to": end(el, "TargetItem", "TargetNode"),
                    **common_tail,
                }
            )
            continue
        obj = {
            **base,
            "category": _category(cls, slot),
            "tag": tag_of[did],
            "parent": pid.get(parent_did) if parent_did else None,
            "slot": slot,
            "dexpi_id": did,
            **common_tail,
        }
        nodes = el.find(f"Components[@property='{NODES}']")
        if nodes is not None:
            obj["ports"] = [{"class": n.get("type")} for n in nodes.findall("Object")]
        refs = {}
        for r in el.findall("References"):
            refs[r.get("property")] = [ref_value(t.lstrip("#")) for t in r.get("objects").split()]
        if refs:
            obj["references"] = refs
        objects.append(obj)

    return {
        "schema": SCHEMA,
        "plant": plant,
        "revision": revision,
        "dexpi": {
            "name": root.get("name"),
            "uri": root.get("uri"),
            "plant_model_id": pm.get("id"),
            "imports": [{"prefix": i.get("prefix"), "source": i.get("source")} for i in root.findall("Import")],
        },
        "documents": [doc],
        "objects": objects,
        "connections": connections,
    }


def drop_rejected(pf: dict) -> tuple[list[str], int]:
    """Take rejected objects out of a plantfile, as a review in Schemantics does: the format has no `rejected`, and a
    file holding one is refused. Their parts (nozzles) and the connections that end on them go too, and references to
    them. Returns (the rejected tags, how many connections went)."""
    rejected = [o for o in pf["objects"] if o["status"] == "rejected"]
    if not rejected:
        return [], 0
    gone, size = {o["id"] for o in rejected}, 0
    while len(gone) != size:  # parts of parts
        size = len(gone)
        gone |= {o["id"] for o in pf["objects"] if o.get("parent") in gone}

    def points_at(target: str | None) -> bool:
        return (target or "").partition("#")[0] in gone

    pf["objects"] = [o for o in pf["objects"] if o["id"] not in gone]
    kept = [
        c
        for c in pf["connections"]
        if not (
            points_at(c.get("parent")) or any(points_at((c.get(side) or {}).get("object")) for side in ("from", "to"))
        )
    ]
    dropped, pf["connections"] = len(pf["connections"]) - len(kept), kept
    for o in pf["objects"]:
        if "references" in o:
            refs = {k: [t for t in v if not points_at(t)] for k, v in o["references"].items()}
            o["references"] = {k: v for k, v in refs.items() if v}
            if not o["references"]:
                del o["references"]
    return [_local_tag(o) or o["id"] for o in rejected], dropped


def missing_items(pf: dict, sheet: dict) -> list[dict]:
    """Items of the drawing that the plantfile doesn't have: rejecting an item in Schemantics deletes it there. An
    item added to the plant after the export looks the same, so these are listed for an engineer, never removed."""
    from .dexpi.graphics.fresh import _ident
    from .dexpi.ids import mint_dexpi_id

    there = {o.get("dexpi_id") for o in pf.get("objects") or []}
    return [
        i
        for i in sheet.get("items") or []
        if (i.get("provenance") or {}).get("review") != "rejected"  # our own export leaves these out
        and _ident(i.get("dexpi_id") or mint_dexpi_id(i["class"], i["uid"])) not in there
    ]


# ---------- text, in Schemantics's own layout (double-quoted strings, block style, indentless lists) ----------


def _scalar(v) -> str:
    if v is None:
        return "null"
    if v is True or v is False:
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    return json.dumps(str(v), ensure_ascii=False)


def _emit(v, pad: str, out: list[str]) -> None:
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, dict) and x:
                out.append(f"{pad}{k}:")
                _emit(x, pad + "  ", out)
            elif isinstance(x, list) and x:
                out.append(f"{pad}{k}:")
                _emit(x, pad, out)
            else:
                out.append(f"{pad}{k}: {'{}' if x == {} else '[]' if x == [] else _scalar(x)}")
    elif isinstance(v, list):
        for x in v:
            if isinstance(x, dict) and x:
                first = len(out)
                _emit(x, pad + "  ", out)
                out[first] = pad + "- " + out[first][len(pad) + 2 :]
            else:
                out.append(f"{pad}- {_scalar(x)}")


def dump_plantfile(data: dict) -> str:
    out: list[str] = []
    _emit(data, "", out)
    return "\n".join(out) + "\n"


# ---------- reading back: Schemantics review results onto an existing drawing ----------


class NotPlantfile(ValueError):
    pass


def _local_tag(o: dict) -> str | None:
    """The tag our plant uses for this object (valves and in-line parts keep theirs in PipingComponentNumber)."""
    if o.get("tag"):
        return o["tag"]
    return ((o.get("properties") or {}).get("PipingComponentNumber") or {}).get("value")


def review_updates(pf: dict, sheet: dict) -> tuple[list[tuple[dict, dict]], list[str]]:
    """Compare a plantfile with one drawing. Returns ([(item, changed fields)], [tags/ids we cannot place])."""
    from .dexpi.classes import class_kind_ok
    from .dexpi.graphics.fresh import _ident
    from .dexpi.ids import mint_dexpi_id
    from .model.plant import tag_key

    if pf.get("schema") != SCHEMA:
        raise NotPlantfile(str(pf.get("schema")))
    by_did = {_ident(i.get("dexpi_id") or mint_dexpi_id(i["class"], i["uid"])): i for i in sheet.get("items") or []}
    updates, unplaced = [], []
    for o in pf.get("objects") or []:
        if o.get("category") not in ("equipment", "instrument", "valve", "piping_component"):
            continue
        item = by_did.get(o.get("dexpi_id"))
        if item is None:
            unplaced.append(_local_tag(o) or o["id"])
            continue
        fields = {}
        tag = _local_tag(o)
        if tag and tag_key(tag) != tag_key(item.get("tag") or ""):
            fields["tag"] = tag
        cls = local(o.get("class"))
        if cls and cls != item["class"] and item["kind"] != "instrument" and class_kind_ok(cls, item["kind"]):
            fields["class"] = cls
        status = o.get("status")
        prov = item.get("provenance") or {}
        if (
            status in ("confirmed", "rejected")
            and prov.get("review", "proposed" if prov.get("source") == "claude-vision" else "confirmed") != status
        ):
            fields["review"] = status
        if fields:
            updates.append((item, fields))
    return updates, unplaced
