"""check: lint the plant (errors, warnings, info), marking what the unsaved change introduced."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..cli import register
from ..model.check import check_change, check_plant, mark_new
from ..model.diff import load_at_ref
from ..model.plant import Plant
from ..strings import say


def _cfg(p):
    p.add_argument("--drawing", help="only this drawing (default: every drawing)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--root", default=".")


def run_check(root: Path, drawing: str | None = None) -> list[dict]:
    root = Path(root)
    plant = Plant.load(root)
    now = check_plant(plant)
    has_head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=root, capture_output=True).returncode == 0
    head = load_at_ref(root, "HEAD") if has_head else None
    before = check_plant(head) if head else []
    problems = mark_new(now + (check_change(head, plant) if head else []), before)
    if drawing:
        problems = [p for p in problems if p["sheet"] == drawing]
    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(problems, key=lambda p: (order[p["severity"]], not p["new"], p["sheet"], p["rule"], p["name"]))


@register("check", _cfg)
def cmd_check(args) -> int:
    problems = run_check(Path(args.root), args.drawing)
    count = {s: sum(p["severity"] == s for p in problems) for s in ("error", "warning", "info")}
    if args.json:
        print(json.dumps({"counts": count, "problems": problems}, ensure_ascii=False))
    else:
        print(
            say(
                "check_summary",
                errors=count["error"],
                warnings=count["warning"],
                info=count["info"],
                new=sum(p["new"] for p in problems),
            )
        )
        for p in problems:
            if p["severity"] != "info":
                print(f"  {p['severity']:7} {'new ' if p['new'] else '    '}[{p['rule']}] {p['sheet']}: {p['message']}")
    return 1 if count["error"] else 0
