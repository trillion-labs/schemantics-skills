"""Signal lines in DEXPI 2.0.1.

A signal from an instrument function is a SignalConveyingFunction inside that function. Its target is another
instrument function, or the ActuatingFunction that moves a valve (through an ActuatingSystem whose
OperatedValveReference names the valve). A valve with no actuating system gets one. DEXPI has no property for the
signal's purpose (trip, alarm…) or medium; the caller reports that rather than dropping it silently.
"""

from __future__ import annotations

from lxml import etree

from .classes import is_a
from .graphics.emit import point, to_mm
from .ids import mint_dexpi_id
from .xml import local, refs, set_string

PIF = "Plant/Instrumentation.ProcessInstrumentationFunction"
SIGNAL_STROKE = """<Data property="Stroke"><AggregatedDataValue type="Core/Diagram.Stroke">
<Data property="Color"><AggregatedDataValue type="Core/Diagram.Color"><Data property="B"><Integer>0</Integer></Data>
<Data property="G"><Integer>0</Integer></Data><Data property="R"><Integer>0</Integer></Data></AggregatedDataValue></Data>
<Data property="DashStyle"><DataReference data="Core/Diagram.DashStyle.Dash"/></Data>
<Data property="Width"><Double>0.2</Double></Data></AggregatedDataValue></Data>"""


def _ident(s: str) -> str:
    return "".join(c if c.isalnum() or c == "_" else "_" for c in s)


def _components(parent, prop: str):
    c = parent.find(f"Components[@property='{prop}']")
    if c is None:
        c = etree.SubElement(parent, "Components", property=prop)
    return c


def _find(root, oid: str):
    return next((o for o in root.iter("Object") if o.get("id") == oid), None)


def _actuating_function_for(root, valve_id: str) -> str | None:
    systems = {
        o.get("id")
        for o in root.iter("Object")
        if o.get("type") == "Plant/Instrumentation.ActuatingSystem"
        for ovr in o.iter("Object")
        if local(ovr.get("type")) == "OperatedValveReference" and valve_id in refs(ovr, "Valve")
    }
    for af in root.iter("Object"):
        if af.get("type") == "Plant/Instrumentation.ActuatingFunction" and systems & set(refs(af, "Systems")):
            return af.get("id")
    return None


def add_signal(root, signal: dict, src: dict, tgt: dict, src_id: str, tgt_id: str, extent) -> str | None:
    """Write one signal; returns why it could not be written, or None."""
    src_el = _find(root, src_id)
    if src_el is None or src_el.get("type") != PIF:
        return "its source is not an instrument function in this file"
    tgt_el = _find(root, tgt_id)
    if tgt_el is None:
        return "its target is not in this file"
    if tgt_el.get("type") == PIF:
        target = tgt_id
    elif tgt.get("kind") == "piping_component" and is_a(tgt.get("class", ""), "Plant/Piping.OperatedValve"):
        target = _actuating_function_for(root, tgt_id)
        if target is None:  # the valve gets an actuating system and function
            tail = signal["uid"][-10:]
            pm = next(o for o in root.iter("Object") if o.get("type") == "Plant/PlantModel")
            system = etree.SubElement(
                _components(pm, "ActuatingSystems"),
                "Object",
                id=f"ActuatingSystem_{tail}",
                type="Plant/Instrumentation.ActuatingSystem",
            )
            set_string(system, "ActuatingSystemNumber", tgt.get("tag") or "")
            ovr = etree.SubElement(
                _components(system, "OperatedValveReference"),
                "Object",
                id=f"OperatedValveReference_{tail}",
                type="Plant/Instrumentation.OperatedValveReference",
            )
            etree.SubElement(ovr, "References", objects=f"#{tgt_id}", property="Valve")
            af = etree.SubElement(
                _components(src_el, "ActuatingFunctions"),
                "Object",
                id=f"ActuatingFunction_{tail}",
                type="Plant/Instrumentation.ActuatingFunction",
            )
            set_string(af, "ActuatingFunctionNumber", tgt.get("tag") or "")
            etree.SubElement(af, "References", objects=f"#{system.get('id')}", property="Systems")
            target = af.get("id")
    else:
        return "DEXPI signals end at an instrument function or an operated valve"

    sid = _ident(signal.get("dexpi_id") or mint_dexpi_id("SignalConveyingFunction", signal["uid"]))
    scf = etree.SubElement(
        _components(src_el, "SignalConveyingFunctions"),
        "Object",
        id=sid,
        type="Plant/Instrumentation.SignalConveyingFunction",
    )
    etree.SubElement(scf, "References", objects=f"#{src_id}", property="Source")
    etree.SubElement(scf, "References", objects=f"#{target}", property="Target")
    _draw(root, sid, src, tgt, extent)
    return None


def _draw(root, sid: str, src: dict, tgt: dict, extent) -> None:
    """A dashed connector line from one item's centre to the other's, with a right-angled corner."""
    dia = next((o for o in root.iter("Object") if o.get("type") == "Core/Diagram.Diagram"), None)
    if dia is None:
        return
    (ax, ay), (bx, by) = (_centre(src), _centre(tgt))
    pts = [to_mm(ax, ay, extent), to_mm(bx, ay, extent), to_mm(bx, by, extent)]
    g = etree.SubElement(_components(dia, "Groups"), "Object", type="Core/Diagram.RepresentationGroup")
    static = etree.SubElement(_components(g, "Groups"), "Object", type="Core/Diagram.Static")
    line = etree.SubElement(_components(static, "Elements"), "Object", type="Core/Diagram.ConnectorLine")
    inner = etree.SubElement(line, "Data", property="InnerPoints")
    for x, y in pts:
        inner.append(point(x, y))
    line.append(etree.fromstring(SIGNAL_STROKE))
    etree.SubElement(g, "References", objects=f"#{sid}", property="Represents")


def _centre(obj: dict) -> tuple[float, float]:
    b = obj["position"]["bbox"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def remove_signal(root, sid: str) -> bool:
    """Remove a signal and whatever draws it. Returns False if it was not in the file."""
    el = _find(root, sid)
    if el is None:
        return False
    el.getparent().remove(el)
    for g in list(root.iter("Object")):
        rep = g.find("References[@property='Represents']")
        if g.get("type") == "Core/Diagram.RepresentationGroup" and rep is not None and rep.get("objects") == f"#{sid}":
            g.getparent().remove(g)
    return True
