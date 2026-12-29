"""Semantic diff between two plants, compared by uid (spec §1)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .plant import INDEX, OBJECT_TYPES, TYPE_NAMES, Plant, load_yaml, sheet_paths

IGNORED = {"provenance", "confidence"}
# Where and how things are drawn, not what the plant is: ignored by diff_plants(layout=False).
LAYOUT = {"position", "route", "also_at", "dexpi_id", "source", "dexpi_source", "revisions"}
PLURAL = {v: k for k, v in TYPE_NAMES.items()}


def _fields(obj: dict, layout: bool = True) -> dict:
    out = {}
    for k, v in obj.items():
        if k in IGNORED or k == "uid" or (not layout and k in LAYOUT):
            continue
        if k == "attributes":
            for ak, av in (v or {}).items():
                out[f"attributes.{ak}"] = av
        else:
            out[k] = v
    return out


def _objects(plant: Plant) -> dict[str, tuple[str, str, dict]]:
    out = {path_t_obj[2]["uid"]: path_t_obj for path_t_obj in plant.objects()}
    for path, sheet in plant.sheets.items():
        out[sheet["sheet"]["uid"]] = (path, "sheet", sheet["sheet"])
    return out


def diff_plants(base: Plant, head: Plant, layout: bool = True) -> dict:
    """Added, removed and changed objects by uid. layout=False leaves out moves, redrawn routes and drawing files."""
    a, b = _objects(base), _objects(head)
    keys = [*OBJECT_TYPES, "sheets"]
    result = {"added": {k: [] for k in keys}, "removed": {k: [] for k in keys}, "changed": []}
    for uid in sorted(b.keys() - a.keys()):
        path, t, _ = b[uid]
        result["added"][PLURAL.get(t, "sheets")].append({"uid": uid, "sheet": path})
    for uid in sorted(a.keys() - b.keys()):
        path, t, _ = a[uid]
        result["removed"][PLURAL.get(t, "sheets")].append({"uid": uid, "sheet": path})
    for uid in sorted(a.keys() & b.keys()):
        (pa, t, oa), (pb, _, ob) = a[uid], b[uid]
        fa, fb = _fields(oa, layout), _fields(ob, layout)
        fields = {k: [fa.get(k), fb.get(k)] for k in sorted(fa.keys() | fb.keys()) if fa.get(k) != fb.get(k)}
        if pa != pb:
            fields["sheet"] = [pa, pb]
        if fields:
            result["changed"].append({"uid": uid, "type": t, "sheet": pb, "fields": fields})
    return result


def _git_show(repo: Path, ref: str, rel: str) -> bytes | None:
    r = subprocess.run(["git", "show", f"{ref}:{rel}"], cwd=repo, capture_output=True)
    return r.stdout if r.returncode == 0 else None


def load_at_ref(repo: Path, ref: str) -> Plant:
    repo = Path(repo)
    data = _git_show(repo, ref, INDEX)
    index = load_yaml(data) if data else {}
    sheets = {}
    for rel in sheet_paths(index):
        d = _git_show(repo, ref, rel)
        if d is not None:
            sheets[rel] = load_yaml(d)
    return Plant(index=index, sheets=sheets, root=repo)


def diff_worktree(repo: Path, layout: bool = True) -> dict:
    """Changes in the working files since the last saved revision (HEAD)."""
    has_head = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=repo, capture_output=True).returncode == 0
    base = load_at_ref(repo, "HEAD") if has_head else Plant(index={}, sheets={}, root=Path(repo))
    return diff_plants(base, Plant.load(repo), layout)
