"""import-plantfile: bring Schemantics review results back onto a drawing."""

from __future__ import annotations

from pathlib import Path

import yaml

from ..change.ops import _edit
from ..cli import register
from ..plantfile import NotPlantfile, missing_items, review_updates
from ..strings import say
from .dexpi_cmds import find_sheet


def _cfg(p):
    p.add_argument("file", help="plant file downloaded from Schemantics (plantfile/0.1)")
    p.add_argument("--drawing", required=True, help="drawing number it belongs to")
    p.add_argument("--root", default=".")


@register("import-plantfile", _cfg)
def cmd_import_plantfile(args) -> int:
    root = Path(args.root)
    try:
        pf = yaml.safe_load(Path(args.file).read_text())
        if not isinstance(pf, dict):
            raise NotPlantfile("empty")
    except (yaml.YAMLError, NotPlantfile):
        print(say("not_plantfile"))
        return 1
    report: dict = {}

    def fn(plant) -> set[str]:
        rel = find_sheet(plant, args.drawing)
        updates, unplaced = review_updates(pf, plant.sheets[rel])
        report.update(drawing=plant.sheets[rel]["sheet"]["drawing_number"], updates=updates, unplaced=unplaced)
        report["missing"] = missing_items(pf, plant.sheets[rel])
        for item, fields in updates:
            if "review" in fields:
                item["provenance"] = {**(item.get("provenance") or {}), "review": fields["review"]}
            for k in ("tag", "class"):
                if k in fields:
                    item[k] = fields[k]
        return {rel} if updates else set()

    try:
        _edit(root, fn)
    except NotPlantfile:
        print(say("not_plantfile"))
        return 1
    lines = [
        f"{item.get('tag') or item['class']}: " + ", ".join(f"{k} {v}" for k, v in f.items())
        for item, f in report["updates"]
    ]
    print(say("plantfile_imported", sheet=report["drawing"], n=len(lines)))
    for line in lines:
        print("  " + line)
    if report["unplaced"]:
        print(say("plantfile_unplaced", items=", ".join(report["unplaced"])))
    if report["missing"]:
        names = [i.get("tag") or i.get("name") or i["class"] for i in report["missing"]]
        more = f" and {len(names) - 10} more" if len(names) > 10 else ""
        print(say("plantfile_missing", n=len(names), items=", ".join(names[:10]) + more))
    return 0
