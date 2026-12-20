"""init, revise and undo subcommands."""

from __future__ import annotations

from pathlib import Path

from ..cli import register
from schemantics_draw.model.plant import Plant
from schemantics_draw.model.repo import NothingToUndo, init_repo, revise, undo, unsaved_sheets
from schemantics_draw.strings import say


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
    for rel, rev in revise(root, sheets, args.description).items():
        print(say("revised", rev=rev, sheet=names.get(rel, rel)))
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
