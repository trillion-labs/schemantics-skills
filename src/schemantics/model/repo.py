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


class StatusRefused(Exception):
    """A revision status change that isn't allowed; the message says why, in drawing terms."""


class NewErrors(Exception):
    """A save refused because Check finds errors that the last revision didn't have."""

    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(e["message"] for e in errors))
        self.errors = errors


# A revision's life: each step forward; "superseded" is set when a later revision becomes as-built.
LIFECYCLE = ["draft", "issued-for-review", "issued-for-approval", "approved", "issued-for-construction", "as-built"]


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
        cs.write(".gitignore", b".schemantics.lock\ninbox/\n")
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


def _status_paths(root: Path, *paths: str) -> list[str]:
    """Changed or new files among `paths`, names exactly as on disk (-z: no quoting of e.g. Korean names)."""
    out = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--", *paths)
    entries, names, skip = out.split("\0"), [], False
    for e in entries:
        if skip:
            skip = False
            continue
        if len(e) > 3:
            names.append(e[3:])
            skip = e[0] in "RC"  # a rename is followed by its old name
    return sorted(set(names))


def _sheet_files(root: Path, plant: Plant, sheets: list[str]) -> list[str]:
    """The files a revision of these sheets owns: the sheets, the index, source hashes, their drawings."""
    files = {*sheets, "plant.yaml", ".schemantics/sources.json"}
    for rel in sheets:
        f = (plant.sheets[rel]["sheet"].get("source") or {}).get("file")
        if f:
            files.add(f)
    return _status_paths(root, *sorted(files))


def _save(root: Path, files: list[str], message: str) -> None:
    """Record exactly `files` (review I1): other staged or stray files stay as they are."""
    if not files:
        return
    present = [f for f in files if (root / f).exists()]
    if present:
        _git(root, "add", "--", *present)
    _git(root, "commit", "-q", "--only", "-m", message, "--", *files)


def record_revision(root: Path, sheets: list[str], message: str) -> None:
    """Save the current plant files as the revision already written in each sheet (used by imports)."""
    root = Path(root)
    plant = Plant.load(root)
    _save(root, _sheet_files(root, plant, sheets), message)
    for rel in sheets:
        s = plant.sheets[rel]["sheet"]
        _git(root, "tag", rev_tag(s["drawing_number"], s["revisions"][-1]["rev"]))


def _next_rev(revisions: list[dict]) -> str:
    numbers = [int(r["rev"]) for r in revisions if str(r["rev"]).isdigit()]
    return str(max(numbers) + 1 if numbers else 0)


def revise(root: Path, sheets: list[str], description: str, accept: str | None = None) -> dict[str, str]:
    """Save these sheets as their next revision. New errors on them refuse the save (NewErrors), unless `accept`
    gives a person's reason, which is kept with the revision, or the plant has switched the guardrail off."""
    from .check import check_since_saved
    from .sources import check_sources

    root = Path(root)
    with plant_lock(root):
        check_sources(root)  # review I9: never save an altered original DEXPI file into history
        plant = Plant.load(root)
        reason = (accept or "").strip()
        errors: list[dict] = []
        if plant.index.get("save_guardrail", True):
            drawings = {plant.sheets[rel]["sheet"]["drawing_number"] for rel in sheets}
            found = check_since_saved(root, plant)
            errors = [p for p in found if p["new"] and p["severity"] == "error" and p["sheet"] in drawings]
        if errors and not reason:
            raise NewErrors(errors)
        new: dict[str, str] = {}
        with ChangeSet(root) as cs:
            for rel in sheets:
                sheet = plant.sheets[rel]
                rev = _next_rev(sheet["sheet"]["revisions"])
                entry = {
                    "rev": rev,
                    "date": dt.date.today().isoformat(),
                    "status": "issued-for-review",
                    "description": description,
                }
                own = [e for e in errors if e["sheet"] == sheet["sheet"]["drawing_number"]]
                if own:
                    kept = [{"rule": e["rule"], "message": e["message"]} for e in own]
                    entry["accepted_errors"] = {"reason": reason, "errors": kept}
                sheet["sheet"]["revisions"].append(entry)
                cs.write(rel, dump_yaml(sheet).encode())
                new[rel] = rev
        files = _sheet_files(root, Plant.load(root), list(new))
        _save(root, files, f"{description} ({', '.join(f'{r} rev {v}' for r, v in new.items())})")
        for rel, rev in new.items():
            _git(root, "tag", rev_tag(plant.sheets[rel]["sheet"]["drawing_number"], rev))
    return new


def changed_plant_files(root: Path) -> list[str]:
    """Plant files changed since the last revision (tracked files anywhere, new files only if plant files)."""
    tracked = set(filter(None, _git(root, "ls-files", "-z", "--", *_existing(root)).split("\0")))
    return [f for f in _status_paths(root, *_existing(root)) if f in tracked or _is_plant_file(f)]


def undo(root: Path) -> list[str]:
    root = Path(root)
    with plant_lock(root):
        files = changed_plant_files(root)
        if not files:
            raise NothingToUndo()
        tracked = set(filter(None, _git(root, "ls-files", "-z", "--", *files).split("\0")))
        if tracked:
            _git(root, "checkout", "HEAD", "--", *sorted(tracked))
        for rel in set(files) - tracked:
            if _is_plant_file(rel):  # review I5: never delete exports or notes kept in the plant folder
                (root / rel).unlink(missing_ok=True)
    return sorted(tracked | {f for f in files if _is_plant_file(f)})


def _is_plant_file(rel: str) -> bool:
    return rel == "plant.yaml" or rel.endswith((".plant.yaml", ".dexpi-source.xml")) or rel.startswith(".schemantics/")


def unsaved_sheets(root: Path) -> list[str]:
    """Sheets with changes since their last revision."""
    return [f for f in changed_plant_files(root) if f.endswith(".plant.yaml")]


def set_status(
    root: Path,
    drawing: str,
    rev: str,
    status: str,
    *,
    by: str,
    date: str | None = None,
    installed_by: str | None = None,
    note: str | None = None,
    reopen: str | None = None,
) -> dict:
    """Move one revision of a drawing to `status`, recording who and when; saved straight away (R7).

    Only forward, unless `reopen` gives a reason. `as-built` needs the installation date; `by` is then the person
    who verified it, and the drawing's previous as-built revision becomes superseded."""
    root = Path(root)
    by = (by or "").strip()
    if not by:
        raise StatusRefused("Say who did this step (a person's name).")
    if status not in LIFECYCLE:
        raise StatusRefused(f"Unknown status {status!r}; use one of {', '.join(LIFECYCLE[1:])}.")
    if status == "as-built" and not date:
        raise StatusRefused("Give the date it was installed and verified.")
    with plant_lock(root):
        plant = Plant.load(root)
        found = [(r, s) for r, s in plant.sheets.items() if s["sheet"]["drawing_number"] == drawing]
        if not found:
            raise StatusRefused(f"No drawing {drawing} in this plant.")
        rel, sheet = found[0]
        if rel in unsaved_sheets(root):
            raise StatusRefused(f"{drawing} has unsaved changes. Save them as a revision or discard them first.")
        revisions = sheet["sheet"]["revisions"]
        target = next((r for r in revisions if str(r["rev"]) == str(rev)), None)
        if target is None:
            raise StatusRefused(f"{drawing} has no revision {rev}.")
        current = target.get("status")
        if current == "superseded":
            raise StatusRefused(f"Revision {rev} of {drawing} is superseded by a later as-built revision.")
        backwards = current in LIFECYCLE and LIFECYCLE.index(status) <= LIFECYCLE.index(current)
        if backwards and not reopen:
            raise StatusRefused(
                f"Revision {rev} of {drawing} is already {current}; going back needs a reason (reopen)."
            )
        day = date or dt.date.today().isoformat()
        step = {"status": status, "date": day, "by": by}
        notes = [f"Reopened: {reopen}"] if backwards else []
        if note:
            notes.append(note)
        if notes:
            step["note"] = "; ".join(notes)
        target["status"] = status
        target.setdefault("history", []).append(step)
        if status == "approved":
            target.setdefault("approvals", []).append({"by": by, "date": day})
        if status == "as-built":
            target["installed_date"] = day
            target["verified_by"] = by
            if installed_by:
                target["installed_by"] = installed_by.strip()
            for other in revisions:
                if other is not target and other.get("status") == "as-built":
                    other["status"] = "superseded"
                    other.setdefault("history", []).append(
                        {"status": "superseded", "date": day, "by": by, "note": f"Revision {rev} is now as-built"}
                    )
        with ChangeSet(root) as cs:
            cs.write(rel, dump_yaml(sheet).encode())
        _save(root, _status_paths(root, rel), f"{drawing} revision {rev}: {status} ({by}, {day})")
    return target
