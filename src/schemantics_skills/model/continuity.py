"""Do connected pipes, valves, reducers and branches agree on size and piping class (#26)?

Uses only what the drawing holds, no piping-class library. A size or class that is missing, unreadable or could be
read two ways is skipped, never flagged: a line has one size, so beside a reducer either size may be the right one.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterator

MARKER = "PropertyBreak"  # DEXPI's spec-break marker

# Nominal pipe size in inches -> DN
DN = {0.125: 6, 0.25: 8, 0.375: 10, 0.5: 15, 0.75: 20, 1: 25, 1.25: 32, 1.5: 40, 2: 50, 2.5: 65, 3: 80, 3.5: 90}
DN |= {4: 100, 5: 125, 6: 150, 8: 200, 10: 250, 12: 300, 14: 350, 16: 400, 18: 450, 20: 500, 22: 550, 24: 600}
DN |= {n: n * 25 for n in range(26, 73, 2)}
METRIC = {dn for dn in DN.values() if dn >= 10}  # a bare 6 or 8 means inches
SIZE = re.compile(
    r"""(?P<dn>DN\s*=?\s*)?(?:(?P<whole>\d+)[ -])?(?P<n>\d+(?:\.\d+)?)(?:/(?P<d>\d+))?\s*(?P<unit>"|”|″|''|IN|INCH|MM|A)?"""
)

Size = dict  # what a printed size can mean, as DN: {"in": 250, "dn": 10} for a 10 without a unit


def _read(text: str) -> tuple[str | None, float] | None:
    m = SIZE.fullmatch(text.strip().upper())
    if not m or m["d"] == "0":
        return None
    value = float(m["n"]) / int(m["d"] or 1) + int(m["whole"] or 0)
    metric = m["dn"] or m["unit"] in ("MM", "A")
    return ("dn" if metric else "in" if m["unit"] else None), value


def _meaning(unit: str | None, value: float) -> Size:
    out = {}
    if unit != "dn" and value in DN:
        out["in"] = DN[value]
    if unit == "dn" or (unit is None and value in METRIC):
        out["dn"] = value
    return out


def sizes(text: str | None) -> list[Size]:
    """A printed size as DN values: one for a pipe or valve, two for a reducer (12x10). [] when it can't be read."""
    parts = [_read(p) for p in re.split(r"[xX×]", text or "")]
    if not all(parts):
        return []
    unit = next((u for u, _ in parts if u), None)  # 6x4" gives its unit once
    out = [_meaning(u or unit, v) for u, v in parts]
    return out if all(out) else []


def _one(text: str | None) -> Size | None:
    got = sizes(text)
    return got[0] if len(got) == 1 else None


def _larger(a: Size, b: Size) -> bool:
    """a is larger than b, in the unit they share if there is one, else however the two are read."""
    shared = a.keys() & b.keys()
    return all(a[u] > b[u] for u in shared) if shared else min(a.values()) > max(b.values())


def _same(a: Size, b: Size) -> bool:
    return bool(set(a.values()) & set(b.values()))


class _Sheet:
    def __init__(self, sheet: dict):
        self.items = {i["uid"]: i for i in sheet.get("items") or []}
        self.lines = {ln["uid"]: ln for ln in sheet.get("lines") or []}
        # spec breaks kept as notes on the page, by the pipe or item they belong to
        self.noted = {a.get("attached_to") for a in sheet.get("annotations") or [] if a["kind"] == "spec_break"}
        self.ending: dict[str, list[dict]] = defaultdict(list)  # item -> the lines that start or end at it
        for ln in self.lines.values():
            for uid in {ln[side].get("item") for side in ("from", "to")} - {None}:
                self.ending[uid].append(ln)

    def on(self, line: dict) -> list[dict]:
        """The items a line runs through, without the ones at its two ends."""
        ends = {line[side].get("item") for side in ("from", "to")}
        return [self.items[u] for u in line.get("path") or [] if u in self.items and u not in ends]

    def reducers(self, line: dict) -> list[dict]:
        return [i for i in self.on(line) if i["class"] == "PipeReducer"]

    def run_sizes(self, line: dict) -> list[Size] | None:
        """Every size the line can have along its run; None when that isn't known."""
        out = [_one(line.get("size"))]
        for r in self.reducers(line):
            out += sizes(r.get("size")) or [None]
        return out if all(out) else None

    def marked(self, line: dict) -> bool:
        ends = [line[side].get("item") for side in ("from", "to")]
        if self.noted & ({line["uid"], *(line.get("path") or []), *ends} - {None}):
            return True
        for uid in [*(line.get("path") or []), *ends]:
            item = self.items.get(uid) or {}
            kinds = (item.get("attributes") or {}).get("breaks")
            if item.get("class") == MARKER and (not kinds or "PipingClassBreak" in kinds):
                return True
        return False


def _label(obj: dict) -> str:
    return obj.get("tag") or obj.get("line_number") or obj.get("name") or obj.get("class") or "a pipe"


def _classes(s: _Sheet) -> Iterator[tuple]:
    def differ(lines: list[dict]) -> list[str]:
        given = {ln["spec"].strip().casefold(): ln["spec"].strip() for ln in lines if (ln.get("spec") or "").strip()}
        return [] if any(s.marked(ln) for ln in lines) else sorted(given.values())

    for uid, lines in s.ending.items():
        item = s.items.get(uid)
        if item and item["kind"] == "piping_component" and len(found := differ(lines)) > 1:
            msg = f"The piping class changes at {_label(item)} ({' / '.join(found)}) with no spec break marked"
            yield "class_break_unmarked", uid, _label(item), msg
    for ln in s.lines.values():
        for side in ("from", "to"):
            header = s.lines.get(ln[side].get("line"))
            if header and len(found := differ([header, ln])) > 1:
                msg = f"{_label(ln)} branches off {_label(header)} in another piping class"
                yield (
                    "class_break_unmarked",
                    ln["uid"],
                    _label(ln),
                    f"{msg} ({' / '.join(found)}) with no spec break marked",
                )


def _valves(s: _Sheet) -> Iterator[tuple]:
    around: dict[str, list[dict]] = defaultdict(list)
    for ln in s.lines.values():
        for uid in {*(ln.get("path") or []), ln["from"].get("item"), ln["to"].get("item")} - {None}:
            around[uid].append(ln)
    for uid, lines in around.items():
        valve = s.items.get(uid)
        if not valve or not valve["class"].endswith("Valve") or not _one(valve.get("size")):
            continue
        runs = [s.run_sizes(ln) for ln in lines if ln.get("connection") != "direct"]  # direct: flanged on, no pipe
        if runs and all(runs) and all(_larger(_one(valve["size"]), each) for run in runs for each in run):
            sized = " / ".join(dict.fromkeys(ln["size"] for ln in lines if ln.get("size")))
            msg = f"{_label(valve)} ({valve['size']}) is larger than its pipe ({sized})"
            yield "valve_larger_than_line", uid, _label(valve), msg


def _reducers(s: _Sheet) -> Iterator[tuple]:
    # between two pipes
    for uid, lines in s.ending.items():
        r = s.items.get(uid)
        two = sizes(r.get("size")) if r and r["class"] == "PipeReducer" else []
        if len(two) != 2:
            continue
        known = [ln for ln in lines if _one(ln.get("size")) and not s.reducers(ln)][:2]
        got = [_one(ln["size"]) for ln in known]
        fits = any(all(_same(a, b) for a, b in zip(got, order)) for order in (two, two[::-1]))
        if not fits:
            pipes = " and ".join(ln["size"] for ln in known)
            yield "reducer_mismatch", uid, _label(r), f"{_label(r)} ({r['size']}) doesn't match its pipes ({pipes})"
    # along one pipe: the reducers must meet, and the pipe's size must be one of theirs
    for ln in s.lines.values():
        along, size = s.reducers(ln), _one(ln.get("size"))
        pairs = [sizes(r.get("size")) for r in along]
        if not along or not size or any(len(p) != 2 for p in pairs):
            continue
        runs = [[p[0], p[1]] for p in (pairs[0], pairs[0][::-1])]
        for a, b in pairs[1:]:
            runs = [run + [y] for run in runs for x, y in ((a, b), (b, a)) if _same(run[-1], x)]
        if not any(_same(size, each) for run in runs for each in run):
            shown = ", ".join(r["size"] for r in along)
            msg = f"The reducers on {_label(ln)} ({shown}) don't match each other or the pipe ({ln['size']})"
            yield "reducer_mismatch", along[0]["uid"], _label(along[0]), msg


def _branches(s: _Sheet) -> Iterator[tuple]:
    for ln in s.lines.values():
        for side in ("from", "to"):
            header, tee = s.lines.get(ln[side].get("line")), ln[side].get("after")
            # a pipe that ends at the tee isn't known to be the header: DEXPI files cut a run at every tee
            if not header or tee in {header["from"].get("item"), header["to"].get("item")} - {None}:
                continue
            branch, main = s.run_sizes(ln), s.run_sizes(header)
            if branch and main and all(_larger(b, m) for b in branch for m in main):
                msg = f"{_label(ln)} ({ln['size']}) is larger than the pipe it branches off, {_label(header)} ({header['size']})"
                yield "branch_larger_than_header", ln["uid"], _label(ln), msg


def continuity(sheet: dict) -> list[tuple[str, str, str, str]]:
    """(rule, uid, name, message) for each place where size or piping class doesn't carry through."""
    s = _Sheet(sheet)
    return [p for rule in (_classes, _valves, _reducers, _branches) for p in rule(s)]
