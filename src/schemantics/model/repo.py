"""Plant folder setup, numbered revisions and undo. History is kept with git; engineers never see git words."""

from __future__ import annotations

import datetime as dt
import re
import subprocess
from pathlib import Path

import yaml

from .changeset import ChangeSet
from .lock import plant_lock
from .plant import Plant, dump_yaml
from .ulid import new_uid

PLANT_PATHS = ["plant.yaml", "units", "drawings", ".schemantics"]


class NothingToUndo(Exception):
    pass


def _git(root: Path, *args: str, check: bool = True) -> str:
    ident = []
    if not subprocess.run(["git", "config", "user.email"], cwd=root, capture_output=True, text=True).stdout.strip():
        ident = ["-c", "user.name=schemantics", "-c", "user.email=schemantics@localhost"]
    r = subprocess.run(["git", *ident, *args], cwd=root, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout


def _existing(root: Path) -> list[str]:
    return [p for p in PLANT_PATHS if (root / p).exists()]


def init_repo(root: Path, name: str) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        _git(root, "init", "-q")
    index = {"schema_version": 1, "plant": {"uid": new_uid(), "name": name}, "units": []}
    with ChangeSet(root, check=False) as cs:
        cs.write("plant.yaml", yaml.safe_dump(index, sort_keys=False).encode())
        cs.write(".gitignore", b".schemantics.lock\n")
    _git(root, "add", "plant.yaml", ".gitignore")
    _git(root, "commit", "-qm", f"Plant {name} set up")


def rev_tag(drawing_number: str, rev: str) -> str:
    """Revision marker name; keeps non-Latin letters, never empty (git refuses an empty name part)."""
    name = re.sub(r"[^\w.-]+", "-", drawing_number).strip("-.") or "sheet"
    name = re.sub(r"\.{2,}", ".", name).removesuffix(".lock")
    return f"{name}/rev-{rev}"


def tag_exists(root: Path, tag: str) -> bool:
    r = subprocess.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"], cwd=root, capture_output=True)
    return r.returncode == 0


def record_revision(root: Path, sheets: list[str], message: str) -> None:
    """Save the current plant files as the revision already written in each sheet (used by imports)."""
    root = Path(root)
    plant = Plant.load(root)
    _git(root, "add", "-A", "--", *_existing(root))
    _git(root, "commit", "-qm", message)
    for rel in sheets:
        s = plant.sheets[rel]["sheet"]
        _git(root, "tag", rev_tag(s["drawing_number"], s["revisions"][-1]["rev"]))


def _next_rev(revisions: list[dict]) -> str:
    numbers = [int(r["rev"]) for r in revisions if str(r["rev"]).isdigit()]
    return str(max(numbers) + 1 if numbers else 0)


def revise(root: Path, sheets: list[str], description: str) -> dict[str, str]:
    root = Path(root)
    with plant_lock(root):
        plant = Plant.load(root)
        new: dict[str, str] = {}
        with ChangeSet(root) as cs:
            for rel in sheets:
                sheet = plant.sheets[rel]
                rev = _next_rev(sheet["sheet"]["revisions"])
                sheet["sheet"]["revisions"].append(
                    {
                        "rev": rev,
                        "date": dt.date.today().isoformat(),
                        "status": "issued-for-review",
                        "description": description,
                    }
                )
                cs.write(rel, dump_yaml(sheet).encode())
                new[rel] = rev
        _git(root, "add", "-A", "--", *_existing(root))
        _git(root, "commit", "-qm", f"{description} ({', '.join(f'{r} rev {v}' for r, v in new.items())})")
        for rel, rev in new.items():
            _git(root, "tag", rev_tag(plant.sheets[rel]["sheet"]["drawing_number"], rev))
    return new


def changed_plant_files(root: Path) -> list[str]:
    out = _git(root, "status", "--porcelain", "--untracked-files=all", "--", *_existing(root))
    return sorted(line[3:] for line in out.splitlines() if line.strip())


def undo(root: Path) -> list[str]:
    root = Path(root)
    with plant_lock(root):
        files = changed_plant_files(root)
        if not files:
            raise NothingToUndo()
        tracked = set(_git(root, "ls-files", "--", *files).split())
        if tracked:
            _git(root, "checkout", "HEAD", "--", *sorted(tracked))
        for rel in set(files) - tracked:
            (root / rel).unlink(missing_ok=True)
    return files


def unsaved_sheets(root: Path) -> list[str]:
    """Sheets with changes since their last revision."""
    return [f for f in changed_plant_files(root) if f.endswith(".plant.yaml")]
