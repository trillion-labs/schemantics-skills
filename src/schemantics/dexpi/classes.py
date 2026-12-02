"""Class rules from the bundled DEXPI 2.0.1 model (spec §1 rule 5)."""

from __future__ import annotations

from functools import lru_cache

from schemantics._vendor.pidkg.metamodel import Metamodel

UNCLASSIFIED = {"UnclassifiedEquipment": "equipment", "UnclassifiedPipingComponent": "piping_component"}


@lru_cache(maxsize=1)
def metamodel() -> Metamodel:
    return Metamodel()


@lru_cache(maxsize=None)
def qualified(cls: str) -> str | None:
    try:
        return metamodel().resolve(cls)
    except KeyError:
        return None


def is_a(cls: str, target: str) -> bool:
    q = qualified(cls)
    return bool(q) and metamodel().is_a(q, target)


@lru_cache(maxsize=None)
def class_kind_ok(cls: str, kind: str) -> bool:
    if cls in UNCLASSIFIED:
        return UNCLASSIFIED[cls] == kind
    q = qualified(cls)
    if q is None:
        return False
    if kind == "equipment":
        return is_a(cls, "Plant/ProcessEquipment.TaggedPlantItem") or q.startswith("Plant/Equipment.")
    if kind == "piping_component":
        return is_a(cls, "Plant/Piping.PipingComponent")
    if kind == "instrument":
        return q.startswith("Plant/Instrumentation.") or is_a(cls, "Plant/Piping.InlineMeasuringElement")
    return False
