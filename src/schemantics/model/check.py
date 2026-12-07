"""Check: lint-style rules over a plant, like a compiler's errors and warnings.

Rule names follow Schemantics' own checks where one exists (duplicate_tag, missing_tag, unconnected_nozzle,
open_pipe_end, broken_reference, instrument_without_loop, unconfirmed, unpaired_offpage). Errors mean the model is
wrong; warnings mean something an engineer should look at; info is context (e.g. positions not on the drawing).
"""

from __future__ import annotations

from .plant import Plant, tag_key


def _problem(rule: str, severity: str, sheet: str, uid: str, name: str, message: str) -> dict:
    return {"rule": rule, "severity": severity, "sheet": sheet, "uid": uid, "name": name, "message": message}


def check_plant(plant: Plant) -> list[dict]:
    out: list[dict] = []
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

        # trip_without_target: a trip must end at a valve, directly or through relays
        trips = [s for s in sheet.get("signals") or [] if s.get("purpose") == "trip"]
        for s in trips:
            if not _reaches_valve(s["to"], trips, items, set()):
                out.append(
                    _problem(
                        "trip_without_target",
                        "warning",
                        dn,
                        s["uid"],
                        f"trip from {name(s['from'])}",
                        f"The trip from {name(s['from'])} does not reach a valve",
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


def _reaches_valve(uid: str, trips: list[dict], items: dict, seen: set[str]) -> bool:
    item = items.get(uid)
    if item is None or uid in seen:
        return False
    if item["kind"] == "piping_component" and item["class"].endswith("Valve"):
        return True
    seen.add(uid)
    return any(_reaches_valve(s["to"], trips, items, seen) for s in trips if s["from"] == uid)


def mark_new(problems: list[dict], before: list[dict]) -> list[dict]:
    """Flag the problems that the change since `before` introduced (same rule on the same object counts as old)."""
    old = {(p["rule"], p["uid"]) for p in before}
    return [{**p, "new": (p["rule"], p["uid"]) not in old} for p in problems]
