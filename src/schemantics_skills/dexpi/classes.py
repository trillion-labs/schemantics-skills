"""Class rules from the bundled DEXPI 2.0.1 model (spec §1 rule 5)."""

from __future__ import annotations

from functools import lru_cache

from schemantics_skills._vendor.pidkg.metamodel import Metamodel

UNCLASSIFIED = {"UnclassifiedEquipment": "equipment", "UnclassifiedPipingComponent": "piping_component"}
# The DEXPI base each placeholder is declared under when a file is written (a local ConcreteClass).
UNCLASSIFIED_SUPER = {
    "UnclassifiedEquipment": "Plant/ProcessEquipment.ProcessEquipment",
    "UnclassifiedPipingComponent": "Plant/Piping.PipingComponent",
}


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
    q = UNCLASSIFIED_SUPER.get(cls) or qualified(cls)
    return bool(q) and metamodel().is_a(q, target)


def on_pipe(cls: str) -> bool:
    """Drawn on a pipe: a valve or fitting, or a marker where the pipe's class changes (a spec break)."""
    return cls == "PropertyBreak" or is_a(cls, "Plant/Piping.PipingComponent")


@lru_cache(maxsize=None)
def class_kind_ok(cls: str, kind: str) -> bool:
    if cls in UNCLASSIFIED:
        return UNCLASSIFIED[cls] == kind
    q = qualified(cls)
    if q is None or metamodel().classes[q].abstract:  # an abstract base can't be written to a DEXPI file
        return False
    if kind == "equipment":
        return is_a(cls, "Plant/ProcessEquipment.TaggedPlantItem") or q.startswith("Plant/Equipment.")
    if kind == "piping_component":
        return on_pipe(cls)
    if kind == "instrument":
        return q.startswith("Plant/Instrumentation.") or is_a(cls, "Plant/Piping.InlineMeasuringElement")
    return False


@lru_cache(maxsize=None)
def component_number_property(cls: str) -> str | None:
    """Where a piping component's printed number goes: most classes have PipingComponentNumber, but some
    (SafetyValveOrFitting) only have PositionNumber."""
    q = UNCLASSIFIED_SUPER.get(cls) or qualified(cls)
    props = metamodel().props(q) if q else {}
    return next((p for p in ("PipingComponentNumber", "PositionNumber") if p in props), None)
