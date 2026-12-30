"""import-pidkg: bring sheets read by the pid-to-kg procedure into the plant."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from ..cli import register
from ..importers.pidkg import ImportEmpty, from_pidkg
from ..model.changeset import ChangeSet
from ..model.line_numbers import fill_from_numbers
from ..model.lock import plant_lock
from ..model.plant import dump_yaml
from ..model.repo import record_revision
from ..strings import say
from .dexpi_cmds import import_clash, slug, unit_id


def _cfg(p):
    p.add_argument("work_dir", help="pid-to-kg work folder (with extract/ and kg/graph.json)")
    p.add_argument("--unit", required=True)
    p.add_argument("--drawing", required=True, help="the original drawing file (PDF or image)")
    p.add_argument("--root", default=".")


def _check_pages(pages: list[Path]) -> str | None:
    """Validate each page file against our page model; the first problem, in words, or None."""
    from pydantic import ValidationError

    from ..reader.models import PageExtraction

    for f in pages:
        try:
            PageExtraction.model_validate(json.loads(f.read_text()))
        except json.JSONDecodeError as e:
            return f"{f.name}: not valid JSON ({e.msg}, line {e.lineno})"
        except ValidationError as e:
            err = e.errors()[0]
            where = ".".join(str(x) for x in err["loc"])
            return f"{f.name}: {where}: {err['msg']}"
    return None


@register("import-pages", _cfg)
def cmd_import_pages(args) -> int:
    """Import the page files written while reading a drawing (schemantics read …), no graph needed."""
    pages = sorted((Path(args.work_dir) / "extract").glob("page_*.json"))
    problem = _check_pages(pages)
    if problem:
        print(say("page_file_invalid", problem=problem))
        return 1
    return cmd_import_pidkg(args)


def cmd_import_pidkg(args) -> int:
    root, work, drawing = Path(args.root), Path(args.work_dir), Path(args.drawing)
    graph_file = work / "kg/graph.json"
    graph = json.loads(graph_file.read_text()) if graph_file.exists() else None
    drawing_rel = f"drawings/{drawing.name}"
    sheets = {}
    try:
        pages = sorted((work / "extract").glob("page_*.json"))
        for page_file in pages:
            extraction = json.loads(page_file.read_text())
            routes_file = work / "routes" / page_file.name
            routes = json.loads(routes_file.read_text()).get("routes") if routes_file.exists() else None
            number = drawing.stem if len(pages) == 1 else f"{drawing.stem}-{extraction.get('page', 1)}"
            markups_file = work / "pages" / f"page_{extraction.get('page', 1):02d}" / "markups.json"
            markups = json.loads(markups_file.read_text()).get("areas") if markups_file.exists() else None
            sheet = from_pidkg(
                graph, extraction, drawing_rel=drawing_rel, routes=routes, default_number=number, markups=markups
            )
            sheets[f"units/{unit_id(args.unit)}/{slug(sheet['sheet']['drawing_number'])}.plant.yaml"] = sheet
    except ImportEmpty as e:
        print(say("import_empty", reason=str(e)))
        return 1
    if not sheets:
        print(say("import_empty", reason="no sheets found"))
        return 1
    with plant_lock(root):
        index = yaml.safe_load((root / "plant.yaml").read_text())
        clash = import_clash(root, index, list(sheets), [s["sheet"]["drawing_number"] for s in sheets.values()])
        if clash:
            print(say("drawing_exists", sheet=clash))
            return 1
        if (root / drawing_rel).exists() and (root / drawing_rel).read_bytes() != drawing.read_bytes():
            print(say("drawing_file_exists", file=drawing.name))
            return 1
        unit = unit_id(args.unit)
        entry = next((u for u in index.setdefault("units", []) if u["id"] == unit), None)
        if entry is None:
            entry = {"id": unit, "name": args.unit, "sheets": []}
            index["units"].append(entry)
        for sheet in sheets.values():
            fill_from_numbers(sheet, index)
        for rel in sheets:
            if rel not in entry["sheets"]:
                entry["sheets"].append(rel)
        with ChangeSet(root) as cs:
            cs.write(drawing_rel, drawing.read_bytes())
            for rel, sheet in sheets.items():
                cs.write(rel, dump_yaml(sheet).encode())
            cs.write("plant.yaml", dump_yaml(index).encode())
        record_revision(root, list(sheets), f"Import {drawing.name} (revision 0)")
    for sheet in sheets.values():
        name = sheet["sheet"]["drawing_number"]
        print(say("imported", sheet=name, n=len(sheet["items"])) + " " + say("revised", rev="0", sheet=name))
    return 0


register("import-pidkg", _cfg)(cmd_import_pidkg)  # older name, same import
