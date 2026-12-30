"""Take objects out of a DEXPI file without leaving anything that points at them.

DEXPI refuses a reference to a missing object and a container with nothing in it, so what only existed because of a
removed object (its symbol and labels, a valve's actuator, a signal that ended on it) goes with it.
"""

from __future__ import annotations

from itertools import groupby

from lxml import etree

from .xml import components, index_ids, refs

# These are nothing without the object they name, so they go with it. Any other reference is only dropped.
GOES_WITH_IT = {
    "Core/Diagram.RepresentationGroup": {"Represents"},
    "Core/Diagram.ConnectorLine": {"Source", "Target"},
    "Core/Diagram.AttributeRepresentation": {"Object"},
    "Plant/Diagram.PipingNodePosition": {"Node"},
    "Plant/Instrumentation.OperatedValveReference": {"Valve"},
    "Plant/Instrumentation.ActuatingFunction": {"Systems"},
    "Plant/Instrumentation.SignalConveyingFunction": {"Source", "Target"},
    "Plant/Instrumentation.MeasuringLineFunction": {"Source", "Target"},
}
# ...and these are nothing without the part that went.
NEEDS_ITS_PARTS = {
    "Core/Diagram.Static": "Elements",
    "Core/Diagram.TextTemplate": "Fragments",
    "Core/Diagram.Text": "Template",
    "Plant/Instrumentation.ActuatingSystem": "OperatedValveReference",
}


def delete(root, *object_ids: str) -> None:
    """Remove these objects and everything that cannot stay without them."""
    ids = index_ids(root)
    doomed = [ids[i] for i in object_ids if i in ids]
    while doomed:
        gone: set[str] = set()
        for el in doomed:
            gone |= _detach(el)
        doomed = []
        for ref in [r for r in root.iter("References") if gone & set(_targets(r))]:
            owner = ref.getparent()
            left = [t for t in _targets(ref) if t not in gone]
            if left:
                ref.set("objects", " ".join(f"#{t}" for t in left))
            elif ref.get("property") in GOES_WITH_IT.get(owner.get("type"), ()):
                doomed.append(owner)
            else:
                owner.remove(ref)


def _targets(ref) -> list[str]:
    return [t.lstrip("#") for t in ref.get("objects").split()]


def _detach(el) -> set[str]:
    """Take an element out, with the container it leaves empty and an owner that is nothing without it.
    Returns the ids that went."""
    gone = {o.get("id") for o in el.iter("Object") if o.get("id")}
    holder = el.getparent()
    if holder is None:
        return gone  # already out
    holder.remove(el)
    owner = holder.getparent()
    if owner is None or len(holder):
        return gone
    owner.remove(holder)
    if NEEDS_ITS_PARTS.get(owner.get("type")) == holder.get("property"):
        gone |= _detach(owner)
    return gone


def remove_from_pipe(root, item_id: str) -> bool:
    """Remove an item on a pipe and close the gap: the pipes on its two sides become one, in the data and as drawn.
    Returns False when the closed pipe could not be drawn, because the file doesn't place its ends."""
    item = index_ids(root)[item_id]
    pipes = components(item.getparent().getparent(), "Connections")
    into = next((p for p in pipes if refs(p, "TargetItem") == [item_id]), None)
    out = next((p for p in pipes if refs(p, "SourceItem") == [item_id]), None)
    if into is None or out is None:
        delete(root, item_id)
        return True
    nodes = {n.get("id") for n in components(item, "Nodes")}
    # a direct connection has no length of its own, so the real pipe is the one that stays
    keep, drop, ends = (into, out, ("TargetItem", "TargetNode"))
    if into.get("type") != "Plant/Piping.Pipe" and out.get("type") == "Plant/Piping.Pipe":
        keep, drop, ends = (out, into, ("SourceItem", "SourceNode"))
    for prop in ends:
        _point_to(keep, prop, refs(drop, prop))
    was_drawn, still_drawn = _join_drawn(root, nodes, keep)
    _keep_drawn_with(root, drop.get("id"), keep.get("id"))
    delete(root, item_id, drop.get("id"))
    return still_drawn or not was_drawn


def _join_drawn(root, nodes: set[str], pipe) -> tuple[bool, bool]:
    """Make the lines drawn up to and away from these nodes one line, through where the item was.
    Returns whether the pipe was drawn before, and whether it still is."""
    positions = [o for o in root.iter("Object") if o.get("type") == "Plant/Diagram.PipingNodePosition"]
    at = {n: p for p in positions for n in refs(p, "Node")}
    mine = {at[n].get("id") for n in nodes if n in at}
    drawn = [o for o in root.iter("Object") if o.get("type") == "Core/Diagram.ConnectorLine"]
    before = next((c for c in drawn if set(refs(c, "Target")) & mine), None)
    after = next((c for c in drawn if set(refs(c, "Source")) & mine), None)
    line = before if before is not None else after
    if line is None:
        return False, False
    points = []
    for c, end in ((before, "Target"), (after, "Source")):
        if c is None:
            continue
        corners = [_xy(p) for p in c.findall("Data[@property='InnerPoints']/AggregatedDataValue")]
        where = [_xy(p) for i in refs(c, end) for p in _position(root, i)]
        points += corners + where if end == "Target" else where + corners
    source = refs(before, "Source") if before is not None else _placed(at, refs(pipe, "SourceNode"))
    target = refs(after, "Target") if after is not None else _placed(at, refs(pipe, "TargetNode"))
    if not source or not target:
        return True, False
    _point_to(line, "Source", source)
    _point_to(line, "Target", target)
    _set_corners(line, points)
    if before is not None and after is not None:
        _detach(after)
    return True, True


def _keep_drawn_with(root, dropped: str, kept: str) -> None:
    """Whatever else was drawn with the dropped pipe (its open end, symbols on it) now belongs to the kept one."""
    groups = [o for o in root.iter("Object") if o.get("type") == "Core/Diagram.RepresentationGroup"]
    old = [g for g in groups if refs(g, "Represents") == [dropped]]
    new = next((g for g in groups if refs(g, "Represents") == [kept]), None)
    if new is None:
        for g in old:
            _point_to(g, "Represents", [kept])
        return
    for holder in [h for g in old for h in g.findall("Components")]:
        into = new.find(f"Components[@property='{holder.get('property')}']")
        if into is None:
            into = etree.Element("Components", property=holder.get("property"))
            new.insert(0, into)
        into.extend(list(holder))


def _placed(at: dict, nodes: list[str]) -> list[str]:
    """The ids of these nodes' positions. A position nothing pointed at may have no id yet, so it gets one."""
    for n in nodes:
        if n in at and not at[n].get("id"):
            at[n].set("id", f"{n}_Position")
    return [at[n].get("id") for n in nodes if n in at]


def _position(root, position_id: str) -> list:
    return index_ids(root)[position_id].findall("Data[@property='Position']/AggregatedDataValue")


def _xy(agg) -> tuple[str, str]:
    """A point's coordinates as written, so nothing is rounded on the way."""
    x, y = (agg.find(f"Data[@property='{a}']/*").text for a in ("X", "Y"))
    return x, y


def _set_corners(line, points: list[tuple[str, str]]) -> None:
    data = line.find("Data[@property='InnerPoints']")
    if data is None:
        data = etree.Element("Data", property="InnerPoints")
        line.insert(0, data)
    for old in list(data):
        data.remove(old)
    for xy, _ in groupby(points):  # the same point twice in a row is one corner
        agg = etree.SubElement(data, "AggregatedDataValue", type="Core/Diagram.Point")
        for axis, value in zip(("X", "Y"), xy):
            etree.SubElement(etree.SubElement(agg, "Data", property=axis), "Double").text = value


def _point_to(obj, prop: str, targets: list[str]) -> None:
    ref = obj.find(f"References[@property='{prop}']")
    if not targets:
        if ref is not None:
            obj.remove(ref)
        return
    if ref is None:
        ref = etree.SubElement(obj, "References", property=prop)
    ref.set("objects", " ".join(f"#{t}" for t in targets))
