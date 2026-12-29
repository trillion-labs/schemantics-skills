"""Symbol library: choose a symbol for a class and fit it into a position box."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from ..classes import is_a

SHEET_MM = (420.0, 297.0)  # nominal A3 used for scan sheets and default sizes


@dataclass(frozen=True)
class Symbol:
    name: str
    size: tuple[float, float]
    match: tuple[str, ...]
    primitives: tuple


@dataclass(frozen=True)
class Placement:
    symbol: Symbol
    cx: float  # normalized centre
    cy: float
    w: float  # normalized size after contain-fit
    h: float
    scale: float  # symbol mm -> sheet mm
    rotation: int = 0


@lru_cache(maxsize=1)
def library() -> dict[str, Symbol]:
    raw = json.loads((resources.files("schemantics_skills.symbols") / "library.json").read_text())
    return {
        s["name"]: Symbol(s["name"], tuple(s["size"]), tuple(s["match"]), tuple(map(json.dumps, s["primitives"])))
        for s in raw["symbols"]
    }


def symbol_for(cls: str, kind: str, location: str | None = None) -> Symbol:
    lib = library()
    if kind == "instrument":
        return lib["INSTRUMENT_FIELD" if (location or "field") == "field" else "INSTRUMENT_CONTROL_ROOM"]
    for sym in lib.values():
        for m in sym.match:
            if (
                cls == m
                or cls.endswith(m)
                or is_a(cls, f"Plant/Piping.{m}")
                or is_a(cls, f"Plant/ProcessEquipment.{m}")
            ):
                return sym
    return lib["EQUIPMENT" if kind == "equipment" else "PIPING_COMPONENT"]


def default_size(cls: str, kind: str, location: str | None = None, sheet_mm=SHEET_MM) -> tuple[float, float]:
    w, h = symbol_for(cls, kind, location).size
    return w / sheet_mm[0], h / sheet_mm[1]


def place_symbol(
    cls: str,
    bbox: list[float],
    kind: str = "piping_component",
    location: str | None = None,
    sheet_mm=SHEET_MM,
    rotation: int = 0,
) -> Placement:
    sym = symbol_for(cls, kind, location)
    x0, y0, x1, y1 = bbox
    bw, bh = (x1 - x0) * sheet_mm[0], (y1 - y0) * sheet_mm[1]  # box in mm
    sw, sh = sym.size if rotation % 180 == 0 else (sym.size[1], sym.size[0])
    scale = min(bw / sw, bh / sh)
    w, h = sw * scale / sheet_mm[0], sh * scale / sheet_mm[1]
    return Placement(sym, (x0 + x1) / 2, (y0 + y1) / 2, w, h, scale, rotation)


def primitives(sym: Symbol) -> list[dict]:
    return [json.loads(p) for p in sym.primitives]
