"""Schema validation plus the spec's validator rules R1–R8 (spec §1)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

from jsonschema import Draft202012Validator

from .plant import Plant, tag_key


@dataclass(frozen=True)
class Issue:
    rule: str
    path: str
    uid: str | None
    message: str


def _schema_dir() -> Path:
    packaged = resources.files("schemantics") / "_schema"
    if packaged.is_dir():
        return Path(str(packaged))
    return Path(__file__).resolve().parents[3] / "schema"


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads((_schema_dir() / name).read_text()))


def _class_rule():
    """Rule 5 checker; available once the DEXPI metamodel is vendored (Task 4)."""
    try:
        from schemantics.dexpi.classes import class_kind_ok
    except ModuleNotFoundError:
        return None
    return class_kind_ok


def validate(plant: Plant) -> list[Issue]:
    issues: list[Issue] = []
    for e in _validator("plant-index.v1.schema.json").iter_errors(plant.index):
        issues.append(Issue("schema", "plant.yaml", None, e.message))
    for kind, patterns in (plant.index.get("tag_format") or {}).items():
        for pat in patterns if isinstance(patterns, list) else []:
            try:
                re.compile(pat)
            except (re.error, TypeError) as e:
                issues.append(
                    Issue("tag_format", "plant.yaml", None, f"tag_format {kind}: {pat!r} is not a valid pattern ({e})")
                )
    schema_ok = set()
    for path, sheet in plant.sheets.items():
        errs = list(_validator("plant.v1.schema.json").iter_errors(sheet))
        for e in errs:
            issues.append(Issue("schema", path, None, f"{'/'.join(map(str, e.path))}: {e.message}"))
        if not errs:
            schema_ok.add(path)
    if len(schema_ok) != len(plant.sheets):
        return issues  # rules assume schema-valid sheets
    issues += _rule1(plant)
    issues += _rules_2_3(plant)
    issues += _rule4(plant)
    issues += _rule5(plant)
    issues += _rule6(plant)
    issues += _rule7(plant)
    issues += _rule8(plant)
    issues += _rule9(plant)
    return issues


def _rule1(plant: Plant) -> list[Issue]:
    seen: dict[str, list[str]] = defaultdict(list)
    for path, sheet in plant.sheets.items():
        seen[sheet["sheet"]["uid"]].append(path)
        for _, t, obj in ((path, t, o) for p, t, o in plant.objects() if p == path):
            seen[obj["uid"]].append(path)
            for n in obj.get("nozzles") or []:
                seen[n["uid"]].append(path)
    return [
        Issue("R1", paths[0], uid, f"id {uid} is used more than once: {', '.join(sorted(set(paths)))}")
        for uid, paths in seen.items()
        if len(paths) > 1
    ]


def _rules_2_3(plant: Plant) -> list[Issue]:
    idx = plant.by_uid()
    out: list[Issue] = []

    def kind(uid):
        hit = idx.get(uid)
        return (hit[1], hit[2].get("kind"), hit[2]) if hit else (None, None, None)

    def bad(path, uid, msg):
        out.append(Issue("R2", path, uid, msg))

    in_paths: dict[str, list[str]] = defaultdict(list)
    for path, t, obj in plant.objects():
        uid = obj["uid"]
        if t == "line":
            for p in obj["path"]:
                tt, k, o = kind(p)
                inline = k == "instrument" and "Inline" in (o or {}).get("class", "")
                if not (tt == "item" and (k == "piping_component" or inline)):
                    bad(path, uid, f"line path entry {p} is not a valve or fitting")
                else:
                    in_paths[p].append(uid)
            for end in (obj["from"], obj["to"]):
                _check_end(end, uid, path, kind, bad, plant)
        elif t == "signal":
            for end in (obj["from"], obj["to"]):
                if kind(end)[0] != "item":
                    bad(path, uid, f"signal end {end} is not an item")
        elif t == "loop":
            for m in obj["members"]:
                if kind(m["uid"])[0] != "item":
                    bad(path, uid, f"loop member {m['uid']} is not an item")
        elif t == "item":
            if obj.get("part_of") and kind(obj["part_of"])[1] != "equipment":
                bad(path, uid, "part_of must point to equipment")
            m = obj.get("measures")
            if m and "item" in m and kind(m["item"])[0] != "item":
                bad(path, uid, "measures.item is not an item")
            if m and "line" in m:
                lt, _, lobj = kind(m["line"])
                if lt != "line" or ("after" in m and m["after"] not in lobj["path"]):
                    bad(path, uid, "measures.line/after does not match a line path")
    for comp, lines in in_paths.items():
        if len(lines) > 1:
            out.append(Issue("R3", idx[comp][0], comp, f"{comp} is in the path of {len(lines)} lines"))
    for path, t, obj in plant.objects():
        if (
            t == "item"
            and obj["kind"] == "piping_component"
            and obj["uid"] not in in_paths
            and not _is_line_end(plant, obj["uid"])
        ):
            out.append(Issue("R3", path, obj["uid"], f"{obj.get('tag') or obj['uid']} is not on any line"))
    return out


def _is_line_end(plant: Plant, uid: str) -> bool:
    return any(
        t == "line" and (o["from"].get("item") == uid or o["to"].get("item") == uid) for _, t, o in plant.objects()
    )


def _check_end(end: dict, line_uid: str, path: str, kind, bad, plant: Plant) -> None:
    if "item" in end:
        t, k, obj = kind(end["item"])
        if t != "item" or k not in ("equipment", "piping_component"):
            bad(path, line_uid, f"line end {end['item']} is not equipment or a fitting")
        elif "nozzle" in end and end["nozzle"] not in {n["uid"] for n in obj.get("nozzles") or []}:
            bad(path, line_uid, f"nozzle {end['nozzle']} is not on {end['item']}")
    elif "line" in end:
        t, _, obj = kind(end["line"])
        if t != "line" or end["line"] == line_uid:
            bad(path, line_uid, f"tee target {end['line']} is not another line")
        elif "after" in end and end["after"] not in obj["path"]:
            bad(path, line_uid, f"tee 'after' {end['after']} is not in that line's path")
    elif "connector" in end and kind(end["connector"])[0] != "connector":
        bad(path, line_uid, f"{end['connector']} is not an off-page connector")
    elif "boundary" in end and kind(end["boundary"])[0] != "boundary":
        bad(path, line_uid, f"{end['boundary']} is not a boundary")


def _rule4(plant: Plant) -> list[Issue]:
    out = []
    for path, t, obj in plant.objects():
        pos = obj.get("position")
        if pos:
            x0, y0, x1, y1 = pos["bbox"]
            if not (x0 < x1 and y0 < y1):
                out.append(Issue("R4", path, obj["uid"], f"position box of {obj.get('tag') or obj['uid']} is inverted"))
    for path, sheet in plant.sheets.items():
        for a in sheet.get("review_areas") or []:
            x0, y0, x1, y1 = a["bbox"]
            if not (x0 < x1 and y0 < y1):
                out.append(Issue("R4", path, a["uid"], f"marked area {a['uid']} is inverted"))
    return out


def _rule5(plant: Plant) -> list[Issue]:
    check = _class_rule()
    if check is None:
        return []
    return [
        Issue("R5", path, obj["uid"], f"class {obj['class']} does not fit kind {obj['kind']}")
        for path, t, obj in plant.objects()
        if t == "item" and not check(obj["class"], obj["kind"])
    ]


def _rule6(plant: Plant) -> list[Issue]:
    out = []
    lines = [o for _, t, o in plant.objects() if t == "line"]
    for path, t, obj in plant.objects():
        if t != "connector":
            continue
        side = "to" if obj["direction"] == "out" else "from"
        n = sum(1 for ln in lines if ln[side].get("connector") == obj["uid"])
        if n != 1:
            out.append(Issue("R6", path, obj["uid"], f"off-page connector must be the {side} end of exactly one line"))
    return out


INSTRUMENT_ROLES = {"sensor", "switch", "controller", "relay", "readout"}


def _rule7(plant: Plant) -> list[Issue]:
    idx = plant.by_uid()
    out = []
    for path, t, obj in plant.objects():
        if t != "loop":
            continue
        for m in obj["members"]:
            hit = idx.get(m["uid"])
            k = hit[2].get("kind") if hit else None
            ok = (k == "instrument") if m["role"] in INSTRUMENT_ROLES else k in ("piping_component", "equipment")
            if not ok:
                out.append(Issue("R7", path, obj["uid"], f"member {m['uid']} cannot have role {m['role']}"))
    return out


def _rule8(plant: Plant) -> list[Issue]:
    out = []
    for path, sheet in plant.sheets.items():
        revs = sheet["sheet"]["revisions"]
        dates = [r["date"] for r in revs]
        if dates != sorted(dates) or len({r["rev"] for r in revs}) != len(revs):
            out.append(Issue("R8", path, sheet["sheet"]["uid"], "revisions must be in date order with unique numbers"))
    return out


def _rule9(plant: Plant) -> list[Issue]:
    """R9 (review I6): on one drawing, an equipment or instrument tag names one item among its siblings.
    Piping component numbers are left out: they legitimately repeat (the DEXPI reference has C1 twice)."""
    out = []
    for path, sheet in plant.sheets.items():
        seen: dict[tuple, str] = {}
        for item in sheet.get("items") or []:
            if not item.get("tag") or item["kind"] not in ("equipment", "instrument"):
                continue
            key = (item.get("part_of"), tag_key(item["tag"]))
            if key in seen:
                out.append(Issue("R9", path, item["uid"], f"tag {item['tag']} is used twice on this drawing"))
            else:
                seen[key] = item["uid"]
    return out
