"""validate and diff subcommands."""

from __future__ import annotations

import json
from pathlib import Path

from ..cli import register
from schemantics_draw.model.diff import diff_worktree, load_at_ref
from schemantics_draw.model.plant import Plant
from schemantics_draw.model.validate import validate
from schemantics_draw.oss_backend import diff_draw_plants
from schemantics_draw.strings import say


def _cfg_validate(p):
    p.add_argument("--root", default=".")


@register("validate", _cfg_validate)
def cmd_validate(args) -> int:
    issues = validate(Plant.load(Path(args.root)))
    if not issues:
        print(say("validate_ok"))
        return 0
    print(say("validate_issues", n=len(issues)))
    for i in issues:
        print(f"  [{i.rule}] {i.path}: {i.message}")
    return 1


def _cfg_diff(p):
    p.add_argument("refs", nargs="*", help="base and head revisions")
    p.add_argument("--root", default=".")
    p.add_argument("--worktree", action="store_true", help="changes since the last saved revision")
    p.add_argument("--base-dir")
    p.add_argument("--head-dir")


@register("diff", _cfg_diff)
def cmd_diff(args) -> int:
    root = Path(args.root)
    if args.base_dir and args.head_dir:
        d = diff_draw_plants(Plant.load(Path(args.base_dir)), Plant.load(Path(args.head_dir)))
    elif args.worktree or not args.refs:
        d = diff_worktree(root)
    else:
        base, head = (args.refs + ["HEAD"])[:2]
        d = diff_draw_plants(load_at_ref(root, base), load_at_ref(root, head))
    print(json.dumps(d, indent=1))
    return 0
