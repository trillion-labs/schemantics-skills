"""What to call things when telling an engineer about them: never an internal uid."""

from __future__ import annotations

from ..strings import say
from .plant import Plant


def labels(plant: Plant) -> dict[str, str]:
    """uid -> name for everything on the drawings: a tag or line number, a signal by its two ends, a loop by its name,
    and a sheet by its drawing number."""
    objects = {uid: (t, obj) for uid, (_, t, obj) in plant.by_uid().items()}

    def own(uid: str) -> str:
        t, o = objects.get(uid, ("", {}))
        return o.get("tag") or o.get("line_number") or o.get("name") or o.get("class") or say(f"name_{t or 'missing'}")

    def label(uid: str) -> str:
        t, o = objects[uid]
        if t == "signal":
            return say("name_signal_between", source=own(o["from"]), target=own(o["to"]))
        if t == "loop":
            return say("name_loop_named", name=o["name"])
        if t == "connector":
            return say("name_connector_to", sheet=o.get("other_sheet") or "?")
        return own(uid)

    drawings = {s["sheet"]["uid"]: s["sheet"]["drawing_number"] for s in plant.sheets.values()}
    return {**{uid: label(uid) for uid in objects}, **drawings}
