"""`schemantics change <operation>`: the only way Claude edits a plant."""

from __future__ import annotations

import json
from pathlib import Path

from schemantics_draw.change import ops
from ..cli import register
from schemantics_draw.model.changeset import ChangeRejected
from schemantics_draw.model.lock import PlantBusy
from schemantics_draw.model.plant import AmbiguousRef, Plant, UnknownRef
from schemantics_draw.model.sources import SourceModified
from schemantics_draw.strings import say


def _cfg(p):
    sub = p.add_subparsers(dest="op", required=True)
    a = sub.add_parser("add-item")
    a.add_argument("--class", dest="cls", required=True)
    a.add_argument("--kind", required=True, choices=["equipment", "piping_component", "instrument"])
    a.add_argument("--tag")
    a.add_argument("--near", required=True, help="tag or id of an item to place it next to")
    a.add_argument("--location", choices=["field", "control-room", "local-panel", "dcs", "plc", "sis"])
    a.add_argument("--measures", help="tag or id of what an instrument measures")
    i = sub.add_parser("insert-in-line")
    i.add_argument("--line", required=True, help="line number, or tag/id of any item on the line")
    i.add_argument("--after", help="tag or id of the item it goes after (default: start of the line)")
    i.add_argument("--class", dest="cls", required=True)
    i.add_argument("--tag")
    i.add_argument("--actuator", choices=["manual", "pneumatic", "electric", "hydraulic", "solenoid"])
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
    for sp in (a, i, r, s, t, m):
        sp.add_argument("--root", default=".")
        sp.add_argument("--json", action="store_true", help="print the change details as JSON")


def _summary(root: Path, changes: list) -> str:
    idx = Plant.load(root).by_uid()

    def name(uid):
        o = idx.get(uid, (None, None, {}))[2]
        return o.get("tag") or o.get("line_number") or o.get("class") or uid

    added, removed, updated = [], [], {}
    for change in changes:
        uid = change.get("id")
        label = name(uid) if uid in idx else uid
        before, after = change.get("before"), change.get("after")
        if before in (None, {}) and after not in (None, {}):
            added.append(label)
        elif after in (None, {}) and before not in (None, {}):
            removed.append(label)
        else:
            updated.setdefault(label, []).append(str(change.get("field")))
    parts = [f"added {label}" for label in dict.fromkeys(added)]
    parts += [f"removed {label}" for label in dict.fromkeys(removed)]
    parts += [f"updated {label} ({', '.join(fields)})" for label, fields in updated.items()]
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
                location=args.location,
                measures=args.measures,
            )
        elif args.op == "insert-in-line":
            d = ops.insert_in_line(
                root, line=args.line, after=args.after, cls=args.cls, tag=args.tag, actuator=args.actuator
            )
        elif args.op == "remove":
            d = ops.remove(root, ref=args.ref)
        elif args.op == "add-signal":
            d = ops.add_signal(root, frm=args.frm, to=args.to, type=args.type, purpose=args.purpose)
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
