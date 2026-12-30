"""Read a pipe's size, service and piping class from its line number, e.g. 8"-GNL-3-BB (#25).

A value given on the drawing always wins. A value read from the number is listed in the line's
provenance.from_number, so it follows the number when that is corrected and is never written into the plant's
original DEXPI file as if the file had said it.
"""

from __future__ import annotations

import re

PARTS = {"size": "size", "service": "service", "class": "spec"}  # named part of the pattern -> field of the line
NAMES = ("size", "service", "number", "class")
# size-service-number, then the class if there is one. The size needs its unit, and the class a letter: in
# 10"-P-660-007 the last part is a sequence number behind an area number, not a class.
USUAL = re.compile(
    r"""(?P<size>(?:\d+[ -])?\d+(?:/\d+|\.\d+)?\s?(?:"|”|″|'')|DN\s?\d+)"""
    r"""-(?P<service>[A-Za-z][A-Za-z0-9]*)-(?P<number>\d+[A-Za-z]?)(?:-(?P<class>[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*))?"""
)


def _patterns(index: dict) -> list[re.Pattern]:
    """The plant's own line formats that name their parts; without any, the usual form."""
    own = []
    for pat in (index.get("tag_format") or {}).get("line") or []:
        try:
            compiled = re.compile(pat)
        except (re.error, TypeError):
            continue  # validate reports it
        if compiled.groupindex:
            own.append(compiled)
    return own or [USUAL]


def number_parts(number: str, index: dict) -> dict[str, str] | None:
    """The line fields a number gives, or None when it doesn't follow the plant's form."""
    for pattern in _patterns(index):
        m = pattern.fullmatch(number.strip())
        if m:
            found = m.groupdict()
            return {field: found[part].strip() for part, field in PARTS.items() if found.get(part)}
    return None


def fill_line(line: dict, index: dict) -> bool:
    """Take the values of one line from its number again. Returns whether anything changed."""
    prov = line.get("provenance") or {}
    before = {f: line.get(f) for f in PARTS.values()}, prov.get("from_number")
    for field in prov.get("from_number") or []:
        line.pop(field, None)
    parts = number_parts(line.get("line_number") or "", index) or {}
    taken = sorted(f for f in parts if not line.get(f))
    line.update({f: parts[f] for f in taken})
    prov = {k: v for k, v in prov.items() if k != "from_number"}  # a copy: importers share one between objects
    if taken:
        prov["from_number"] = taken
    if prov:
        line["provenance"] = prov
    return before != ({f: line.get(f) for f in PARTS.values()}, prov.get("from_number"))


def fill_from_numbers(sheet: dict, index: dict) -> int:
    """fill_line for every line of a sheet; returns how many changed."""
    return sum([fill_line(line, index) for line in sheet.get("lines") or []])


def set_by_hand(line: dict, field: str) -> None:
    """The value was given by a person: the number no longer decides it."""
    prov = line.get("provenance") or {}
    left = [f for f in prov.get("from_number") or [] if f != field]
    line["provenance"] = {k: v for k, v in prov.items() if k != "from_number"} | ({"from_number": left} if left else {})


def without_parsed(sheet: dict) -> dict:
    """The sheet as its source gives it, without the values read from line numbers."""
    lines = []
    for line in sheet.get("lines") or []:
        parsed = (line.get("provenance") or {}).get("from_number") or []
        lines.append({k: v for k, v in line.items() if k not in parsed})
    return {**sheet, "lines": lines}
