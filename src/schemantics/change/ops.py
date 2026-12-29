"""Safe change operations: the only way Claude changes a plant (spec R5/D8).

Each operation takes the plant lock, refuses if an original DEXPI file was altered, edits the in-memory plant,
saves through a ChangeSet (validated, all-or-nothing) and returns the change since the last revision.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Callable

from ..dexpi.graphics.symbols import default_size
from ..model.changeset import ChangeSet
from ..model.diff import diff_worktree
from ..model.line_numbers import NAMES, fill_from_numbers, fill_line, set_by_hand
from ..model.lock import plant_lock
from ..model.plant import Plant, dump_yaml, tag_key
from ..model.sources import check_sources
from ..model.ulid import new_uid

PROV = {"source": "moc-edit"}
GAP = 0.006
ATTR_KEYS = {"tag", "name", "size", "actuator", "fail_position", "normal_position", "location"}
LINE_KEYS = {"line_number", "size", "service", "spec"}


class ChangeRefused(Exception):
    pass


def _edit(root: Path, fn: Callable[[Plant], set[str]]) -> dict:
    root = Path(root)
    with plant_lock(root):
        check_sources(root)
        plant = Plant.load(root)
        touched = fn(plant)
        with ChangeSet(root) as cs:
            for rel in touched:
                cs.write(rel, dump_yaml(plant.sheets[rel]).encode())
    return diff_worktree(root)


def _locate(plant: Plant, ref: str) -> tuple[str, str, dict]:
    uid = plant.resolve(ref)
    return plant.by_uid()[uid]


def _center(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _free_spot(sheet: dict, anchor: list[float], w: float, h: float) -> list[float]:
    """Right of the anchor, else below, stepping out until no item box overlaps."""
    boxes = [i["position"]["bbox"] for i in sheet["items"]]
    for step in range(1, 40):
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            cx = (anchor[2] + GAP + w / 2) if dx > 0 else (anchor[0] - GAP - w / 2) if dx < 0 else _center(anchor)[0]
            cy = (anchor[3] + GAP + h / 2) if dy > 0 else (anchor[1] - GAP - h / 2) if dy < 0 else _center(anchor)[1]
            cx += dx * (step - 1) * (w + GAP)
            cy += dy * (step - 1) * (h + GAP)
            box = [round(cx - w / 2, 5), round(cy - h / 2, 5), round(cx + w / 2, 5), round(cy + h / 2, 5)]
            if (
                0 <= box[0]
                and box[2] <= 1
                and 0 <= box[1]
                and box[3] <= 1
                and not any(_overlaps(box, b) for b in boxes)
            ):
                return box
    raise ChangeRefused("No free space next to the anchor item on this sheet")


def add_item(
    root: Path,
    *,
    cls: str,
    kind: str,
    tag: str | None,
    near: str | None = None,
    bbox: str | None = None,
    sheet: str | None = None,
    location: str | None = None,
    measures: str | None = None,
) -> dict:
    """Add an item next to another one (--near), or exactly where it is drawn on the scan (--bbox)."""

    def fn(plant: Plant) -> set[str]:
        if bbox is not None:
            rel, box, prov = _sheet_for(plant, sheet), _parse_box(bbox), {"source": "manual"}
        else:
            rel, _, anchor = _locate(plant, near)
            w, h = default_size(cls, kind, location)
            box, prov = _free_spot(plant.sheets[rel], anchor["position"]["bbox"], w, h), PROV
        item = {
            "uid": new_uid(),
            "kind": kind,
            "class": cls,
            "tag": tag,
            "position": {"bbox": box},
            "provenance": prov,
        }
        if kind == "instrument":
            item["location"] = location or "field"
            if measures:
                item["measures"] = {"item": plant.resolve(measures)}
        plant.sheets[rel]["items"].append(item)
        return {rel}

    return _edit(root, fn)


def _parse_box(text: str) -> list[float]:
    try:
        b = [round(float(v), 5) for v in text.split(",")]
    except ValueError:
        b = []
    if len(b) != 4 or not (0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1):
        raise ChangeRefused(f"{text} is not a box on the sheet: give x0,y0,x1,y1 between 0 and 1, left/top first")
    return b


def _sheet_for(plant: Plant, drawing: str | None) -> str:
    if drawing is None:
        if len(plant.sheets) == 1:
            return next(iter(plant.sheets))
        raise ChangeRefused("this plant has more than one drawing: say which with --sheet <drawing number>")
    for rel, s in plant.sheets.items():
        if tag_key(s["sheet"]["drawing_number"]) == tag_key(drawing):
            return rel
    raise ChangeRefused(f"no drawing {drawing} in this plant")


def _line_for(plant: Plant, ref: str) -> tuple[str, dict]:
    uid = plant.resolve(ref)
    path, t, obj = plant.by_uid()[uid]
    if t == "line":
        return path, obj
    for p, tt, o in plant.objects():
        if tt == "line" and uid in o["path"]:
            return p, o
    raise ChangeRefused(f"{ref} is not on a line")


def insert_in_line(
    root: Path,
    *,
    line: str,
    after: str | None,
    cls: str,
    tag: str | None,
    actuator: str | None = None,
    bbox: str | None = None,
) -> dict:
    """Put a valve or fitting into a line's path; with bbox, exactly where it is drawn on the scan."""

    def fn(plant: Plant) -> set[str]:
        rel, ln = _line_for(plant, line)
        sheet = plant.sheets[rel]
        idx = 0
        if after:
            a = plant.resolve(after)
            if a not in ln["path"]:
                raise ChangeRefused(f"{after} is not on that line")
            idx = ln["path"].index(a) + 1
        items = {i["uid"]: i for i in sheet["items"]}
        host = items[ln["path"][idx - 1]] if idx > 0 else (items.get(ln["from"].get("item")) or items[ln["path"][0]])
        hb = host["position"]["bbox"]
        nxt_uid = ln["path"][idx] if idx < len(ln["path"]) else ln["to"].get("item")
        nb = (items.get(nxt_uid) or {}).get("position", {}).get("bbox") if nxt_uid else None
        w, h = default_size(cls, "piping_component")
        if nb:  # between the host and the next item on the pipe, along the pipe, covering neither
            (hx, hy), (nx, ny) = _center(hb), _center(nb)
            hw, hh = hb[2] - hb[0], hb[3] - hb[1]
            # a valve's own shape shows the pipe direction; an instrument bubble's box doesn't
            elongated = host["kind"] == "piping_component" and max(hw, hh) > 1.3 * min(hw, hh)
            vertical = hh > hw if elongated else abs(ny - hy) > abs(nx - hx)
            if vertical:
                w, h = h, w
                lo, hi = (hb[3], nb[1]) if ny > hy else (nb[3], hb[1])
                room = hi - lo
                if room > 0:
                    h = min(h, room * 0.8)
                cx, cy = hx, (lo + hi) / 2 if room > 0 else hb[3] + GAP + h / 2
            else:
                lo, hi = (hb[2], nb[0]) if nx > hx else (nb[2], hb[0])
                room = hi - lo
                if room > 0:
                    w = min(w, room * 0.8)
                cx, cy = (lo + hi) / 2 if room > 0 else hb[2] + GAP + w / 2, hy
        else:
            vertical = (hb[3] - hb[1]) > (hb[2] - hb[0])
            if vertical:
                w, h = h, w
            cx, cy = _center(hb)
            if vertical:
                cy = hb[3] + GAP + h / 2
            else:
                cx = hb[2] + GAP + w / 2
        new = {
            "uid": new_uid(),
            "kind": "piping_component",
            "class": cls,
            "tag": tag,
            "position": {
                "bbox": [round(cx - w / 2, 5), round(cy - h / 2, 5), round(cx + w / 2, 5), round(cy + h / 2, 5)]
            },
            "provenance": PROV,
        }
        if bbox is not None:  # drawn by the engineer on the scan: their box, not ours
            b = _parse_box(bbox)
            new["position"]["bbox"], new["provenance"] = b, {"source": "manual"}
            vertical = (b[3] - b[1]) > (b[2] - b[0])
        if vertical:
            new["position"]["rotation"] = 90
        if actuator:
            new["actuator"] = actuator
        sheet["items"].append(new)
        ln["path"].insert(idx, new["uid"])
        return {rel}

    return _edit(root, fn)


def remove(root: Path, *, ref: str) -> dict:
    def fn(plant: Plant) -> set[str]:
        rel, t, obj = _locate(plant, ref)
        sheet = plant.sheets[rel]
        uid = obj["uid"]
        if t == "item":
            for _, tt, o in plant.objects():
                if tt == "line" and (o["from"].get("item") == uid or o["to"].get("item") == uid):
                    raise ChangeRefused(f"{ref} has pipes connected; remove those lines first")
            sheet["items"] = [i for i in sheet["items"] if i["uid"] != uid]
            for ln in sheet["lines"]:
                ln["path"] = [p for p in ln["path"] if p != uid]
            sheet["signals"] = [s for s in sheet["signals"] if uid not in (s["from"], s["to"])]
            for lp in sheet["loops"]:
                lp["members"] = [m for m in lp["members"] if m["uid"] != uid]
            sheet["loops"] = [lp for lp in sheet["loops"] if lp["members"]]
        elif t == "signal":
            sheet["signals"] = [s for s in sheet["signals"] if s["uid"] != uid]
        elif t == "line":
            if any(
                o["from"].get("line") == uid or o["to"].get("line") == uid
                for _, tt, o in plant.objects()
                if tt == "line"
            ):
                raise ChangeRefused(f"Other lines branch off {ref}; remove those first")
            sheet["lines"] = [ln for ln in sheet["lines"] if ln["uid"] != uid]
        else:
            raise ChangeRefused(f"{ref} cannot be removed with this command")
        return {rel}

    return _edit(root, fn)


def add_signal(root: Path, *, frm: str, to: str, type: str, purpose: str) -> dict:
    def fn(plant: Plant) -> set[str]:
        rel, _, a = _locate(plant, frm)
        b = plant.resolve(to)
        plant.sheets[rel]["signals"].append(
            {"uid": new_uid(), "from": a["uid"], "to": b, "type": type, "purpose": purpose, "provenance": PROV}
        )
        return {rel}

    return _edit(root, fn)


def set_attribute(root: Path, *, ref: str, key: str, value: str) -> dict:
    def fn(plant: Plant) -> set[str]:
        rel, t, obj = _locate(plant, ref)
        if (t == "line" and key in LINE_KEYS) or (t != "line" and key in ATTR_KEYS):
            obj[key] = value
            if t == "line" and key == "line_number":
                fill_line(obj, plant.index)
            elif t == "line":
                set_by_hand(obj, key)
        elif key.startswith("attributes."):
            obj.setdefault("attributes", {})[key.split(".", 1)[1]] = value
        else:
            raise ChangeRefused(f"{key} cannot be changed with this command")
        return {rel}

    return _edit(root, fn)


def move(root: Path, *, ref: str, dx: float, dy: float) -> dict:
    def fn(plant: Plant) -> set[str]:
        rel, _, obj = _locate(plant, ref)
        b = obj["position"]["bbox"]
        nb = [round(b[0] + dx, 5), round(b[1] + dy, 5), round(b[2] + dx, 5), round(b[3] + dy, 5)]
        if not (0 <= nb[0] and nb[2] <= 1 and 0 <= nb[1] and nb[3] <= 1):
            raise ChangeRefused(f"Moving {ref} that far would leave the sheet")
        obj["position"]["bbox"] = nb
        return {rel}

    return _edit(root, fn)


def confirm(root: Path, *, refs: list[str], by: str, sheet: str | None = None, all_on_sheet: bool = False) -> str:
    """Mark items read from a drawing as confirmed by an engineer. Returns a one-line summary."""
    by = by.strip()
    if not by:
        raise ChangeRefused("say who confirms with --by <name>")
    if all_on_sheet == bool(refs):
        raise ChangeRefused("name the items to confirm, or use --all with --sheet <drawing no.>")
    if all_on_sheet and not sheet:
        raise ChangeRefused("--all needs --sheet <drawing no.>")
    root = Path(root)
    with plant_lock(root):
        check_sources(root)
        plant = Plant.load(root)
        if all_on_sheet:
            rel = _sheet_for(plant, sheet)
            targets = [(rel, i) for i in plant.sheets[rel]["items"]]
        else:
            targets = [(r, o) for r, _, o in (_locate(plant, ref) for ref in refs)]
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        touched, done = set(), []
        for rel, item in targets:
            prov = item.get("provenance") or {}
            if prov.get("source") != "claude-vision" or prov.get("review") == "confirmed":
                continue
            item["provenance"] = {**prov, "review": "confirmed", "reviewed_by": by, "reviewed_at": now}
            touched.add(rel)
            done.append(item.get("tag") or item.get("name") or item["class"])
        if touched:
            with ChangeSet(root) as cs:
                for rel in touched:
                    cs.write(rel, dump_yaml(plant.sheets[rel]).encode())
    if not done:
        return "nothing to confirm: those items were entered by hand or are already confirmed"
    return f"confirmed {len(done)} item{'s' if len(done) != 1 else ''} ({', '.join(done[:10])}{', …' if len(done) > 10 else ''})"


def mark_area(root: Path, *, bbox: str, state: str, by: str, note: str | None = None, sheet: str | None = None) -> str:
    """Record that an engineer reviewed an area of the drawing, or found it unreadable."""
    by = by.strip()
    if not by:
        raise ChangeRefused("say who marks it with --by <name>")
    box = _parse_box(bbox)
    root = Path(root)
    with plant_lock(root):
        check_sources(root)
        plant = Plant.load(root)
        rel = _sheet_for(plant, sheet)
        area = {"uid": new_uid(), "bbox": box, "state": state, "by": by}
        area["at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        if note:
            area["note"] = note
        plant.sheets[rel].setdefault("review_areas", []).append(area)
        with ChangeSet(root) as cs:
            cs.write(rel, dump_yaml(plant.sheets[rel]).encode())
    return f"marked an area {state} ({area['uid']})"


def unmark_area(root: Path, *, uid: str) -> str:
    root = Path(root)
    with plant_lock(root):
        check_sources(root)
        plant = Plant.load(root)
        for rel, sheet in plant.sheets.items():
            kept = [a for a in sheet.get("review_areas") or [] if a["uid"] != uid]
            if len(kept) != len(sheet.get("review_areas") or []):
                if kept:
                    sheet["review_areas"] = kept
                else:
                    sheet.pop("review_areas")
                with ChangeSet(root) as cs:
                    cs.write(rel, dump_yaml(sheet).encode())
                return f"removed the marked area {uid}"
    raise ChangeRefused(f"no marked area {uid}")


TAG_KINDS = ("equipment", "valve", "instrument", "line")


def tag_format(root: Path, *, kind: str, patterns: list[str], clear: bool = False) -> str:
    """Set (or clear) the plant's own tag rules for one kind, in plant.yaml. Returns a one-line summary.
    A line format may name its parts, (?P<size>…), (?P<service>…), (?P<class>…): the lines are then read again."""
    root = Path(root)
    if not clear and not patterns:
        raise ChangeRefused("give at least one pattern, or --clear")
    for pat in patterns:
        try:
            named = re.compile(pat).groupindex
        except re.error as e:
            raise ChangeRefused(f"{pat!r} is not a valid pattern ({e})") from None
        unknown = [n for n in named if n not in NAMES]
        if kind == "line" and unknown:
            raise ChangeRefused(f"a line format has no part called {unknown[0]}; use {', '.join(NAMES)}")
    with plant_lock(root):
        plant = Plant.load(root)
        formats = dict(plant.index.get("tag_format") or {})
        if clear:
            formats.pop(kind, None)
        else:
            formats[kind] = list(patterns)
        if formats:
            plant.index["tag_format"] = formats
        else:
            plant.index.pop("tag_format", None)
        read = {rel: fill_from_numbers(s, plant.index) for rel, s in plant.sheets.items()} if kind == "line" else {}
        with ChangeSet(root) as cs:
            cs.write("plant.yaml", dump_yaml(plant.index).encode())
            for rel, n in read.items():
                if n:
                    cs.write(rel, dump_yaml(plant.sheets[rel]).encode())
    summary = f"{kind} tags: no format" if clear else f"{kind} tags must match {' or '.join(patterns)}"
    if any(read.values()):
        summary += f"; size, service or class changed on {sum(read.values())} pipe(s)"
    return summary


def save_guardrail(root: Path, *, on: bool) -> str:
    """Whether a revision with new errors needs a reason. On is the default, so only `off` is written down."""
    root = Path(root)
    with plant_lock(root):
        plant = Plant.load(root)
        if on:
            plant.index.pop("save_guardrail", None)
        else:
            plant.index["save_guardrail"] = False
        with ChangeSet(root) as cs:
            cs.write("plant.yaml", dump_yaml(plant.index).encode())
    if on:
        return "save guardrail on: new errors need a reason before a revision is saved"
    return "save guardrail off: revisions are saved even with new errors"
