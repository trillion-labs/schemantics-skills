"""init, revise and undo subcommands."""

from __future__ import annotations

from pathlib import Path

from ..cli import register
from ..errors import plain_message
from ..model.plant import Plant
from ..model.repo import (
    LIFECYCLE,
    NewErrors,
    NothingToUndo,
    StatusRefused,
    init_repo,
    revise,
    set_status,
    undo,
    unsaved_sheets,
)
from ..strings import say


def _cfg_init(p):
    p.add_argument("name")
    p.add_argument("--root", default=".")


@register("init", _cfg_init)
def cmd_init(args) -> int:
    init_repo(Path(args.root), args.name)
    print(say("plant_ready", name=args.name))
    return 0


def _cfg_revise(p):
    p.add_argument("description")
    p.add_argument("--accept", metavar="REASON", help="save even with new errors; the reason is kept with the revision")
    p.add_argument("--sheet", action="append", help="sheet file (default: every changed sheet)")
    p.add_argument("--root", default=".")


@register("revise", _cfg_revise)
def cmd_revise(args) -> int:
    root = Path(args.root)
    sheets = args.sheet or unsaved_sheets(root)
    if not sheets:
        print(say("nothing_to_save"))
        return 1
    names = {rel: sheet["sheet"]["drawing_number"] for rel, sheet in Plant.load(root).sheets.items()}
    try:
        saved = revise(root, sheets, args.description, accept=args.accept)
    except NewErrors as e:
        print(plain_message(e))
        for p in e.errors:
            print(f"  [{p['rule']}] {p['sheet']}: {p['message']}")
        print(say("new_errors_accept"))
        return 1
    for rel, rev in saved.items():
        print(say("revised", rev=rev, sheet=names.get(rel, rel)))
    if args.accept:
        after = Plant.load(root).sheets
        if not any(after[rel]["sheet"]["revisions"][-1].get("accepted_errors") for rel in saved):
            print(say("reason_not_needed"))
    return 0


def _cfg_undo(p):
    p.add_argument("--root", default=".")


@register("undo", _cfg_undo)
def cmd_undo(args) -> int:
    try:
        files = undo(Path(args.root))
    except NothingToUndo:
        print(say("nothing_to_undo"))
        return 1
    print(say("undone", n=len(files)))
    return 0


def _cfg_set_status(p):
    p.add_argument("drawing", help="drawing number")
    p.add_argument("--rev", required=True, help="revision number")
    p.add_argument("--status", required=True, choices=[s for s in LIFECYCLE if s != "draft"])
    p.add_argument("--by", help="who did this step (for as-built: who verified it)")
    p.add_argument("--date", help="YYYY-MM-DD (as-built: the installation date)")
    p.add_argument("--installed-by", help="as-built only: who installed it")
    p.add_argument("--note")
    p.add_argument("--reopen", metavar="REASON", help="go back to an earlier status, with the reason")
    p.add_argument("--root", default=".")


@register("set-status", _cfg_set_status)
def cmd_set_status(args) -> int:
    try:
        set_status(
            Path(args.root),
            args.drawing,
            args.rev,
            args.status,
            by=args.by or "",
            date=args.date,
            installed_by=args.installed_by,
            note=args.note,
            reopen=args.reopen,
        )
    except StatusRefused as e:
        print(say("status_refused", reason=str(e)))
        return 1
    print(say("status_set", sheet=args.drawing, rev=args.rev, status=args.status, by=args.by))
    return 0
