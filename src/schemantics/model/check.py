"""Check: lint-style rules over a plant, like a compiler's errors and warnings.

Rule names follow Schemantics' own checks where one exists (duplicate_tag, missing_tag, unconnected_nozzle,
open_pipe_end, broken_reference, instrument_without_loop, unconfirmed, unpaired_offpage). tag_format checks the
plant's own tag rules from plant.yaml, when it has any; line_number_format lists line numbers it can't read.
Errors mean the model is wrong; warnings mean something an engineer should look at; info is context (e.g. positions
not on the drawing).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .continuity import continuity
from .diff import load_at_ref
from .line_numbers import number_parts
from .plant import Plant, tag_key


def _tag_kind(item: dict) -> str | None:
    if item["kind"] == "piping_component":
        return "valve" if item["class"].endswith("Valve") else None
    return item["kind"]  # equipment, instrument


def _tag_formats(plant: Plant) -> dict[str, list[re.Pattern]]:
    """The plant's own tag rules from plant.yaml; a broken pattern is skipped here (validate reports it)."""
    out: dict[str, list[re.Pattern]] = {}
    for kind, patterns in (plant.index.get("tag_format") or {}).items():
        for pat in patterns or []:
            try:
                out.setdefault(kind, []).append(re.compile(pat))
            except (re.error, TypeError):
                pass
    return out


def _problem(rule: str, severity: str, sheet: str, uid: str, name: str, message: str) -> dict:
    return {"rule": rule, "severity": severity, "sheet": sheet, "uid": uid, "name": name, "message": message}


def _union_area(boxes: list[list[float]]) -> float:
    """Area covered by overlapping boxes, each part counted once."""
    xs = sorted({v for b in boxes for v in (b[0], b[2])})
    total = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        spans = sorted((b[1], b[3]) for b in boxes if b[0] <= x0 and b[2] >= x1)
        covered, top = 0.0, None
        for y0, y1 in spans:
            if top is None or y0 > top:
                covered, top = covered + (y1 - y0), y1
            elif y1 > top:
                covered, top = covered + (y1 - top), y1
        total += (x1 - x0) * covered
    return total


def check_plant(plant: Plant) -> list[dict]:
    out: list[dict] = []
    formats = _tag_formats(plant)
    drawings = {s["sheet"]["drawing_number"] for s in plant.sheets.values()}
    connectors_by_sheet = {s["sheet"]["drawing_number"]: s.get("connectors") or [] for s in plant.sheets.values()}
    for rel, sheet in plant.sheets.items():
        dn = sheet["sheet"]["drawing_number"]
        items = {i["uid"]: i for i in sheet.get("items") or []}
        nozzles = {n["uid"]: i for i in items.values() for n in i.get("nozzles") or []}
        lines = {ln["uid"]: ln for ln in sheet.get("lines") or []}
        ends = {o["uid"] for k in ("connectors", "boundaries") for o in sheet.get(k) or []}
        known = set(items) | set(nozzles) | set(lines) | ends
        name = lambda uid: (items.get(uid) or {}).get("tag") or (items.get(uid) or {}).get("class") or uid  # noqa: E731

        def ref_ok(ref: dict) -> bool:
            target = ref.get("item") or ref.get("line") or ref.get("connector") or ref.get("boundary")
            return (
                target in known
                and (not ref.get("nozzle") or ref["nozzle"] in nozzles)
                and (not ref.get("after") or ref["after"] in items)
            )

        # broken_reference
        for ln in lines.values():
            label = ln.get("line_number") or "a line"
            for side in ("from", "to"):
                if not ref_ok(ln[side]):
                    out.append(
                        _problem(
                            "broken_reference",
                            "error",
                            dn,
                            ln["uid"],
                            label,
                            f"{label}: its {side} end points at something that is not on this drawing",
                        )
                    )
            for u in ln.get("path") or []:
                if u not in items:
                    out.append(
                        _problem(
                            "broken_reference",
                            "error",
                            dn,
                            ln["uid"],
                            label,
                            f"{label}: an item along it is not on this drawing",
                        )
                    )
        for s in sheet.get("signals") or []:
            if s["from"] not in items or s["to"] not in items:
                out.append(
                    _problem(
                        "broken_reference",
                        "error",
                        dn,
                        s["uid"],
                        "signal",
                        "A signal line points at something that is not on this drawing",
                    )
                )

        # duplicate_tag (equipment and instruments, among siblings)
        seen: dict[tuple, str] = {}
        for i in items.values():
            if i.get("tag") and i["kind"] in ("equipment", "instrument"):
                key = (i.get("part_of"), tag_key(i["tag"]))
                if key in seen:
                    out.append(
                        _problem(
                            "duplicate_tag",
                            "error",
                            dn,
                            i["uid"],
                            i["tag"],
                            f"{i['tag']} is used twice on this drawing",
                        )
                    )
                seen.setdefault(key, i["uid"])

        # missing_tag
        for i in items.values():
            if not i.get("tag") and (i["kind"] in ("equipment", "instrument") or i["class"].endswith("Valve")):
                out.append(_problem("missing_tag", "warning", dn, i["uid"], i["class"], f"A {i['class']} has no tag"))

        # not_on_line: a fitting drawn on no pipe (root valve, future stub); kept, but worth a look
        on_line = {u for ln in lines.values() for u in ln.get("path") or []}
        on_line |= {ln[side].get("item") for ln in lines.values() for side in ("from", "to")}
        for i in items.values():
            if i["kind"] == "piping_component" and i["uid"] not in on_line:
                label = i.get("tag") or i.get("name") or i["class"]
                out.append(_problem("not_on_line", "warning", dn, i["uid"], label, f"{label} is not on any line"))

        # unconnected_nozzle
        used = {ln[side].get("nozzle") for ln in lines.values() for side in ("from", "to")}
        for nz_uid, owner in nozzles.items():
            if nz_uid not in used:
                nz = next(n for n in owner.get("nozzles") or [] if n["uid"] == nz_uid)
                label = f"{owner.get('tag') or owner['class']} nozzle {nz.get('name') or ''}".strip()
                out.append(
                    _problem("unconnected_nozzle", "warning", dn, nz_uid, label, f"{label} has no pipe connected")
                )

        # open_pipe_end
        for b in sheet.get("boundaries") or []:
            if (b.get("name") or "").lower() in ("open end", "open pipe end"):
                out.append(
                    _problem(
                        "open_pipe_end",
                        "warning",
                        dn,
                        b["uid"],
                        b["name"],
                        "A pipe ends without a destination (open pipe end)",
                    )
                )

        # instrument_without_loop
        in_loop = {m["uid"] for lp in sheet.get("loops") or [] for m in lp.get("members") or []}
        signalled = {u for s in sheet.get("signals") or [] for u in (s["from"], s["to"])}
        for i in items.values():
            if (
                i["kind"] == "instrument"
                and i["uid"] not in in_loop
                and i["uid"] not in signalled
                and i["class"] != "ProcessSignalGeneratingFunction"
            ):
                out.append(
                    _problem(
                        "instrument_without_loop",
                        "warning",
                        dn,
                        i["uid"],
                        name(i["uid"]),
                        f"{name(i['uid'])} is not part of any loop and has no signal lines",
                    )
                )

        # tag_format: a tag or line number that follows none of the plant's own patterns
        if formats:
            named = [(i["uid"], _tag_kind(i), i.get("tag")) for i in items.values()]
            named += [(ln["uid"], "line", ln.get("line_number")) for ln in lines.values()]
            for uid, kind, tag in named:
                pats = formats.get(kind or "")
                if tag and pats and not any(p.fullmatch(tag) for p in pats):
                    out.append(
                        _problem(
                            "tag_format",
                            "warning",
                            dn,
                            uid,
                            tag,
                            f"{tag} doesn't follow the plant's {kind} format ({' or '.join(p.pattern for p in pats)})",
                        )
                    )
        # line_number_format: numbers we can't take a size or class from, often misread on a scan (one note per drawing)
        if not formats.get("line"):
            unread = {
                ln["line_number"]
                for ln in lines.values()
                if ln.get("line_number")
                and not (ln.get("size") and ln.get("spec"))
                and number_parts(ln["line_number"], plant.index) is None
            }
            if unread:
                shown = sorted(unread)
                more = f" and {len(shown) - 10} more" if len(shown) > 10 else ""
                out.append(
                    _problem(
                        "line_number_format",
                        "info",
                        dn,
                        sheet["sheet"]["uid"],
                        dn,
                        f"No size or class could be read from {len(shown)} line number(s) on {dn}: "
                        f"{', '.join(shown[:10])}{more}. Check them for misreads, or set the plant's own line format",
                    )
                )

        # class_break_unmarked, valve_larger_than_line, reducer_mismatch, branch_larger_than_header
        out += [_problem(rule, "warning", dn, uid, label, msg) for rule, uid, label, msg in continuity(sheet)]

        # subsystems: coloured areas marked on the print, and which items sit in them
        marked_in = [i["subsystem"] for i in sheet["items"] if i.get("subsystem")]
        if marked_in:
            groups = {(s["colour"], s.get("label", "")) for s in marked_in}
            out.append(
                _problem(
                    "subsystems",
                    "info",
                    dn,
                    sheet["sheet"]["uid"],
                    dn,
                    f"{len(marked_in)} items in {len(groups)} marked subsystems, "
                    f"{len(sheet['items']) - len(marked_in)} in none",
                )
            )
        # review_progress / unreadable_area: what an engineer marked on the drawing
        marked = sheet.get("review_areas") or []
        reviewed = [a["bbox"] for a in marked if a["state"] == "reviewed"]
        if reviewed:
            pct = round(100 * _union_area(reviewed))
            out.append(
                _problem(
                    "review_progress", "info", dn, sheet["sheet"]["uid"], dn, f"{pct}% of the drawing marked reviewed"
                )
            )
        for a in marked:
            if a["state"] == "unreadable":
                note = f": {a['note']}" if a.get("note") else ""
                out.append(
                    _problem(
                        "unreadable_area",
                        "warning",
                        dn,
                        a["uid"],
                        "unreadable area",
                        f"An area of {dn} was marked unreadable by {a['by']}{note}",
                    )
                )

        # annotations / annotation_target: notes, set points and tables kept from the drawing
        anns = sheet.get("annotations") or []
        if anns:
            kinds: dict[str, int] = {}
            for a in anns:
                kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
            listed = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in sorted(kinds.items()))
            out.append(
                _problem(
                    "annotations", "info", dn, sheet["sheet"]["uid"], dn, f"{len(anns)} notes and marks kept: {listed}"
                )
            )
        targets = set(items) | set(lines) | ends
        for a in anns:
            if a.get("attached_to") and a["attached_to"] not in targets:
                what = a.get("text") or a["kind"].replace("_", " ")
                out.append(
                    _problem(
                        "annotation_target",
                        "warning",
                        dn,
                        a["uid"],
                        what,
                        f"{what} belongs to {a['attached_to']}, which is not on {dn}",
                    )
                )

        # unconfirmed: read by Claude from a scan, not yet confirmed by an engineer
        for i in items.values():
            prov = i.get("provenance") or {}
            if prov.get("source") == "claude-vision" and prov.get("review") != "confirmed":
                out.append(
                    _problem(
                        "unconfirmed",
                        "warning",
                        dn,
                        i["uid"],
                        name(i["uid"]),
                        f"{name(i['uid'])} was read from the drawing and is not confirmed yet",
                    )
                )

        # trip_without_target: a trip must end at a valve or equipment (a pump, motor...), directly or through relays
        trips = [s for s in sheet.get("signals") or [] if s.get("purpose") == "trip"]
        for s in trips:
            if not _final_elements(s["to"], trips, items):
                out.append(
                    _problem(
                        "trip_without_target",
                        "warning",
                        dn,
                        s["uid"],
                        f"trip from {name(s['from'])}",
                        f"The trip from {name(s['from'])} does not reach a valve or equipment",
                    )
                )

        # unpaired_offpage
        for c in sheet.get("connectors") or []:
            other = c.get("other_sheet")
            label = c.get("name") or c.get("line_number") or "off-page connector"
            if not other or other == "unknown" or other not in drawings:  # normal while a plant is partly imported
                out.append(
                    _problem(
                        "unpaired_offpage",
                        "warning",
                        dn,
                        c["uid"],
                        label,
                        f"{label}: the drawing it continues on is not in this plant",
                    )
                )
            elif c.get("line_number") and not any(
                o.get("line_number") == c["line_number"] for o in connectors_by_sheet.get(other, [])
            ):
                out.append(
                    _problem(
                        "unpaired_offpage",
                        "error",
                        dn,
                        c["uid"],
                        label,
                        f"{label}: no matching off-page connector on {other}",
                    )
                )

        # not_installed: changes approved for the plant but not yet installed and verified (open MOCs)
        for r in sheet["sheet"].get("revisions") or []:
            if r.get("status") in ("approved", "issued-for-construction"):
                out.append(
                    _problem(
                        "not_installed",
                        "info",
                        dn,
                        sheet["sheet"]["uid"],
                        f"revision {r['rev']}",
                        f"Revision {r['rev']} of {dn} is {r['status']} but not yet installed and verified",
                    )
                )

        # read_coverage: what a read of a scan or PDF contains, so Check doesn't look more complete than it is
        if (sheet["sheet"].get("source") or {}).get("kind") in ("scan", "pdf"):
            signals = sheet.get("signals") or []
            n = {
                "instruments": sum(i["kind"] == "instrument" for i in items.values()),
                "valves": sum(i["class"].endswith("Valve") for i in items.values()),
                "lines": len(lines),
                "sized": sum(bool(ln.get("size")) for ln in lines.values()),
                "signals": len(signals),
                "trips": sum(s.get("purpose") == "trip" for s in signals),
            }
            sid = sheet["sheet"]["uid"]
            out.append(
                _problem(
                    "read_coverage",
                    "info",
                    dn,
                    sid,
                    dn,
                    f"Read from the drawing: {n['instruments']} instruments, {n['valves']} valves, "
                    f"{n['lines']} lines ({n['sized']} with a size), {n['signals']} signal lines ({n['trips']} trips)",
                )
            )
            if not n["signals"] and n["instruments"]:
                out.append(
                    _problem(
                        "no_signals_read",
                        "warning",
                        dn,
                        sid,
                        dn,
                        f"No signal lines were read from {dn}, so trip and loop checks can't run on it",
                    )
                )
            if n["lines"] and not n["sized"]:
                out.append(
                    _problem(
                        "no_line_sizes_read",
                        "warning",
                        dn,
                        sid,
                        dn,
                        f"No pipe sizes were read from {dn}, so size changes can't be checked",
                    )
                )

        # valve_position_unknown (context for Play mode)
        for i in items.values():
            if i["class"].endswith("Valve") and not i.get("normal_position"):
                out.append(
                    _problem(
                        "valve_position_unknown",
                        "info",
                        dn,
                        i["uid"],
                        name(i["uid"]),
                        f"{name(i['uid'])}: normal position not on the drawing (Play treats it as open)",
                    )
                )
    return out


def _is_final_element(item: dict) -> bool:
    return item["kind"] == "equipment" or (item["kind"] == "piping_component" and item["class"].endswith("Valve"))


def _final_elements(uid: str, trips: list[dict], items: dict, seen: set[str] | None = None) -> set[str]:
    """The valves and equipment a trip starting at `uid` reaches, following trip signals through relays."""
    seen = set() if seen is None else seen
    item = items.get(uid)
    if item is None or uid in seen:
        return set()
    if _is_final_element(item):
        return {uid}
    seen.add(uid)
    return set().union(*(_final_elements(s["to"], trips, items, seen) for s in trips if s["from"] == uid))


def mark_new(problems: list[dict], before: list[dict]) -> list[dict]:
    """Flag the problems that the change since `before` introduced (same rule on the same object counts as old)."""
    old = {(p["rule"], p["uid"]) for p in before}
    return [{**p, "new": (p["rule"], p["uid"]) not in old} for p in problems]


LOOP_ROLES = ("sensor", "switch", "controller", "final-element")  # a loop without one of these no longer works


def check_change(before: Plant, after: Plant) -> list[dict]:
    """Errors a change introduces against the last revision: a trip or a loop that no longer works."""
    out: list[dict] = []
    for rel, old in before.sheets.items():
        new = after.sheets.get(rel)
        if new is None:
            continue
        dn = new["sheet"]["drawing_number"]
        old_items = {i["uid"]: i for i in old.get("items") or []}
        new_items = {i["uid"]: i for i in new.get("items") or []}
        label = lambda uid: (old_items.get(uid) or {}).get("tag") or (old_items.get(uid) or {}).get("class") or uid  # noqa: E731

        # interlock_broken: a trip now reaches fewer valves or equipment than before (a like-for-like swap is fine)
        old_trips = [s for s in old.get("signals") or [] if s.get("purpose") == "trip"]
        new_trips = [s for s in new.get("signals") or [] if s.get("purpose") == "trip"]
        relayed = {s["to"] for s in old_trips}
        for start in dict.fromkeys(s["from"] for s in old_trips if s["from"] not in relayed):
            was = _final_elements_from(start, old_trips, old_items)
            now = _final_elements_from(start, new_trips, new_items) if start in new_items else set()
            if was and len(now) < len(was):
                lost = ", ".join(sorted(label(u) for u in was - now))
                out.append(
                    _problem(
                        "interlock_broken",
                        "error",
                        dn,
                        start,
                        f"trip from {label(start)}",
                        f"The trip from {label(start)} no longer reaches {lost}",
                    )
                )

        # loop_broken: a loop lost its measurement, controller or final element (a replacement in the same role is fine)
        new_loops = {lp["uid"]: lp for lp in new.get("loops") or []}
        for lp in old.get("loops") or []:
            kept = new_loops.get(lp["uid"]) or {"members": []}
            have = {m["role"] for m in kept["members"] if m["uid"] in new_items}
            lost = [
                m for m in lp["members"] if m["role"] in LOOP_ROLES and m["role"] not in have and m["uid"] in old_items
            ]
            if lost:
                what = ", ".join(f"{label(m['uid'])} ({m['role']})" for m in lost)
                out.append(
                    _problem("loop_broken", "error", dn, lp["uid"], lp["name"], f"Loop {lp['name']} lost {what}")
                )
    return out


def check_since_saved(root: Path, plant: Plant) -> list[dict]:
    """Every problem in the plant as it is now, each marked `new` when the last revision didn't have it."""
    has_head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=root, capture_output=True).returncode == 0
    saved = load_at_ref(root, "HEAD") if has_head else None
    now = check_plant(plant) + (check_change(saved, plant) if saved else [])
    return mark_new(now, check_plant(saved) if saved else [])


def _final_elements_from(start: str, trips: list[dict], items: dict) -> set[str]:
    return set().union(*(_final_elements(s["to"], trips, items) for s in trips if s["from"] == start))
