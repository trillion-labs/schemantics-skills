"""Small helpers over DEXPI 2.0.1 native XML (lxml)."""

from __future__ import annotations

from lxml import etree

PARSER = etree.XMLParser(remove_blank_text=False, resolve_entities=False, no_network=True)


def parse(data: bytes) -> etree._Element:
    return etree.fromstring(data, PARSER)


def local(type_: str | None) -> str:
    return (type_ or "").split(".")[-1].split("/")[-1]


def package(type_: str | None) -> str:
    """'Plant/Piping.BallValve' -> 'Plant/Piping'."""
    return (type_ or "").rsplit(".", 1)[0]


def index_ids(root) -> dict[str, etree._Element]:
    return {o.get("id"): o for o in root.iter("Object") if o.get("id")}


def refs(obj, prop: str) -> list[str]:
    e = obj.find(f"References[@property='{prop}']")
    return [x.lstrip("#") for x in e.get("objects").split()] if e is not None else []


def data_str(obj, prop: str) -> str | None:
    e = obj.find(f"Data[@property='{prop}']")
    if e is None:
        return None
    s = e.find("String")
    if s is not None:
        return s.text
    d = e.find("DataReference")
    if d is not None:
        return d.get("data").split(".")[-1]
    for t in ("Double", "Integer", "Boolean"):
        v = e.find(t)
        if v is not None:
            return v.text
    return None


def data_float(obj, prop: str, default: float = 0.0) -> float:
    e = obj.find(f"Data[@property='{prop}']")
    if e is None:
        return default
    v = e.find("Double") if e.find("Double") is not None else e.find("Integer")
    return float(v.text) if v is not None else default


def point(agg) -> tuple[float, float]:
    """An AggregatedDataValue of type Core/Diagram.Point -> (x, y)."""
    return data_float(agg, "X"), data_float(agg, "Y")


def data_points(obj, prop: str) -> list[tuple[float, float]]:
    e = obj.find(f"Data[@property='{prop}']")
    if e is None:
        return []
    return [point(a) for a in e.findall("AggregatedDataValue")]


def components(obj, prop: str) -> list:
    return obj.findall(f"Components[@property='{prop}']/Object")


def set_string(obj, prop: str, value: str) -> None:
    e = obj.find(f"Data[@property='{prop}']")
    if e is None:
        e = etree.SubElement(obj, "Data", property=prop)
        _place_data(obj, e)
    for c in list(e):
        e.remove(c)
    s = etree.SubElement(e, "String")
    s.text = value


def _data_slot(obj, prop: str):
    e = obj.find(f"Data[@property='{prop}']")
    if e is None:
        e = etree.SubElement(obj, "Data", property=prop)
        _place_data(obj, e)
    for c in list(e):
        e.remove(c)
    return e


def set_multilanguage(obj, prop: str, value: str, lang: str = "en") -> None:
    """A Core/DataTypes.MultiLanguageString with one language, as DEXPI writes descriptions."""
    e = _data_slot(obj, prop)
    mls = etree.SubElement(e, "AggregatedDataValue", type="Core/DataTypes.MultiLanguageString")
    strings = etree.SubElement(mls, "Data", property="SingleLanguageStrings")
    sls = etree.SubElement(strings, "AggregatedDataValue", type="Core/DataTypes.SingleLanguageString")
    etree.SubElement(etree.SubElement(sls, "Data", property="Language"), "String").text = lang
    etree.SubElement(etree.SubElement(sls, "Data", property="Value"), "String").text = value


def set_reference(obj, prop: str, data: str) -> None:
    """An enumeration value, e.g. Plant/Enumerations.LocationClassification.Field."""
    etree.SubElement(_data_slot(obj, prop), "DataReference", data=data)


def _place_data(obj, e) -> None:
    """Keep Data children sorted by property name, as DEXPI writers do."""
    obj.remove(e)
    siblings = [c for c in obj if c.tag == "Data"]
    after = [c for c in siblings if c.get("property") > e.get("property")]
    if after:
        after[0].addprevious(e)
    else:
        obj.append(e)
