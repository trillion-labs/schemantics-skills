"""`schemantics change <operation>`: the only way Claude edits a plant."""

from __future__ import annotations

import json
from pathlib import Path

from ..change import ops
from ..cli import register
from ..model.changeset import ChangeRejected
from ..model.diff import load_at_ref
from ..model.lock import PlantBusy
from ..model.names import labels
from ..model.plant import AmbiguousRef, Plant, UnknownRef
from ..model.sources import SourceModified
from ..strings import say


def _cfg(p):
    sub = p.add_subparsers(dest="op", required=True)
    a = sub.add_parser("add-item")
    a.add_argument("--class", dest="cls", required=True)
    a.add_argument("--kind", required=True, choices=["equipment", "piping_component", "instrument"])
    a.add_argument("--tag")
    where = a.add_mutually_exclusive_group(required=True)
    where.add_argument("--near", help="tag or id of an item to place it next to")
    where.add_argument("--bbox", help="x0,y0,x1,y1 on the sheet (0..1): where the item is drawn")
    a.add_argument("--sheet", help="drawing number, with --bbox when the plant has more than one sheet")
    a.add_argument("--location", choices=["field", "control-room", "local-panel", "dcs", "plc", "sis"])
    a.add_argument("--measures", help="tag or id of what an instrument measures")
    i = sub.add_parser("insert-in-line")
    i.add_argument("--line", required=True, help="line number, or tag/id of any item on the line")
    i.add_argument("--after", help="tag or id of the item it goes after (default: start of the line)")
    i.add_argument("--class", dest="cls", required=True)
    i.add_argument("--tag")
    i.add_argument("--actuator", choices=["manual", "pneumatic", "electric", "hydraulic", "solenoid"])
    i.add_argument("--bbox", help="x0,y0,x1,y1 on the sheet (0..1): where the valve is drawn")
    r = sub.add_parser("remove")
    r.add_argument("ref")
    s = sub.add_parser("add-signal")
    s.add_argument("--from", dest="frm", required=True)
    s.add_argument("--to", required=True)
    s.add_argument(
        "--type",
        default="electrical",
        choices=["electrical", "pneumatic", "hydraulic", "software", "capillary", "mechanical", "unknown"],
    )
    s.add_argument("--purpose", required=True, choices=["measurement", "control", "trip", "alarm", "status"])
    t = sub.add_parser("set-attribute")
    t.add_argument("ref")
    t.add_argument("key")
    t.add_argument("value")
    m = sub.add_parser("move")
    m.add_argument("ref")
    m.add_argument("--dx", type=float, default=0.0)
    m.add_argument("--dy", type=float, default=0.0)
    c = sub.add_parser("confirm", help="an engineer confirms items read from a drawing")
    c.add_argument("refs", nargs="*", help="tags or ids (DRAWING:TAG when a tag is on several drawings)")
    c.add_argument("--by", required=True, help="the engineer's name")
    c.add_argument("--all", dest="all_on_sheet", action="store_true", help="every item read from --sheet")
    c.add_argument("--sheet", help="drawing number, with --all")
    ma = sub.add_parser("mark-area", help="an engineer marks an area of the drawing reviewed or unreadable")
    ma.add_argument("--bbox", required=True, help="x0,y0,x1,y1 on the sheet (0..1)")
    ma.add_argument("--state", required=True, choices=["reviewed", "unreadable"])
    ma.add_argument("--by", required=True, help="the engineer's name")
    ma.add_argument("--note")
    ma.add_argument("--sheet", help="drawing number, when the plant has more than one")
    ua = sub.add_parser("unmark-area", help="remove a marked area")
    ua.add_argument("uid")
    f = sub.add_parser("tag-format", help="the plant's own tag rules for one kind of tag")
    f.add_argument("tag_kind", choices=list(ops.TAG_KINDS))
    f.add_argument("patterns", nargs="*", help="regular expressions; a tag must fully match one")
    f.add_argument("--clear", action="store_true", help="stop checking this kind")
    g = sub.add_parser(
        "save-guardrail", help="whether saving a revision with new errors needs a reason (on by default)"
    )
    g.add_argument("state", choices=["on", "off"])
    for sp in (a, i, r, s, t, m, c, ma, ua, f, g):
        sp.add_argument("--root", default=".")
        sp.add_argument("--json", action="store_true", help="print the change details as JSON")


def _summary(root: Path, d: dict) -> str:
    names = {**labels(load_at_ref(root, "HEAD")), **labels(Plant.load(root))}

    def name(o: dict) -> str:
        return names.get(o["uid"]) or o["uid"]

    parts = [f"added {name(a)}" for k in d["added"] for a in d["added"][k]]
    parts += [f"removed {name(r)}" for k in d["removed"] for r in d["removed"][k]]
    parts += [f"updated {name(c)} ({', '.join(c['fields'])})" for c in d["changed"]]
    return "; ".join(parts) or "nothing"


@register("change", _cfg)
def cmd_change(args) -> int:
    root = Path(args.root)
    try:
        if args.op == "add-item":
            d = ops.add_item(
                root,
                cls=args.cls,
                kind=args.kind,
                tag=args.tag,
                near=args.near,
                bbox=args.bbox,
                sheet=args.sheet,
                location=args.location,
                measures=args.measures,
            )
        elif args.op == "insert-in-line":
            d = ops.insert_in_line(
                root,
                line=args.line,
                after=args.after,
                cls=args.cls,
                tag=args.tag,
                actuator=args.actuator,
                bbox=args.bbox,
            )
        elif args.op == "remove":
            d = ops.remove(root, ref=args.ref)
        elif args.op == "add-signal":
            d = ops.add_signal(root, frm=args.frm, to=args.to, type=args.type, purpose=args.purpose)
        elif args.op == "tag-format":
            summary = ops.tag_format(root, kind=args.tag_kind, patterns=args.patterns, clear=args.clear)
            print(say("changed", summary=summary))
            return 0
        elif args.op == "save-guardrail":
            print(say("changed", summary=ops.save_guardrail(root, on=args.state == "on")))
            return 0
        elif args.op in ("mark-area", "unmark-area"):
            summary = (
                ops.mark_area(root, bbox=args.bbox, state=args.state, by=args.by, note=args.note, sheet=args.sheet)
                if args.op == "mark-area"
                else ops.unmark_area(root, uid=args.uid)
            )
            print(say("changed", summary=summary))
            return 0
        elif args.op == "confirm":
            print(
                say(
                    "changed",
                    summary=ops.confirm(
                        root, refs=args.refs, by=args.by, sheet=args.sheet, all_on_sheet=args.all_on_sheet
                    ),
                )
            )
            return 0
        elif args.op == "set-attribute":
            d = ops.set_attribute(root, ref=args.ref, key=args.key, value=args.value)
        else:
            d = ops.move(root, ref=args.ref, dx=args.dx, dy=args.dy)
    except UnknownRef as e:
        print(say("no_item", ref=e.ref))
        return 1
    except AmbiguousRef as e:
        print(
            say(
                "ambiguous",
                ref=e.ref,
                drawings=", ".join(e.drawings) or "this drawing",
                example=f"{(e.drawings or ['<drawing>'])[0]}:{e.ref}",
            )
        )
        return 1
    except PlantBusy:
        print(say("busy"))
        return 1
    except SourceModified as e:
        print(say("source_modified", path=e.path))
        return 1
    except (ops.ChangeRefused, ChangeRejected) as e:
        print(say("change_refused", reason=str(e)))
        return 1
    print(say("changed", summary=_summary(root, d)))
    if args.json:
        print(json.dumps(d, indent=1))
    return 0
