"""All-or-nothing saves across several files: stage, validate the whole plant, then rename all."""

from __future__ import annotations

import os
from pathlib import Path

from .plant import Plant
from .validate import Issue, validate


class ChangeRejected(Exception):
    def __init__(self, issues: list[Issue]):
        super().__init__("; ".join(i.message for i in issues))
        self.issues = issues


class ChangeSet:
    def __init__(self, root: Path, check: bool = True):
        self.root = Path(root)
        self.check = check
        self.staged: dict[str, bytes | None] = {}

    def write(self, rel: str, data: bytes) -> None:
        self.staged[rel] = data

    def delete(self, rel: str) -> None:
        self.staged[rel] = None

    def __enter__(self) -> "ChangeSet":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            self.staged.clear()
            return False
        self.commit()
        return False

    def commit(self) -> None:
        if self.check:
            plant_files = {r: d for r, d in self.staged.items() if r.endswith(".plant.yaml") or r == "plant.yaml"}
            if plant_files:
                issues = validate(Plant.load(self.root, overrides=plant_files))
                if issues:
                    raise ChangeRejected(issues)
        temps: list[tuple[Path, Path]] = []
        try:
            for rel, data in self.staged.items():
                if data is None:
                    continue
                target = self.root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(f".{target.name}.tmp-{os.getpid()}")
                tmp.write_bytes(data)
                temps.append((tmp, target))
        except BaseException:
            for tmp, _ in temps:
                tmp.unlink(missing_ok=True)
            raise
        for tmp, target in temps:
            os.replace(tmp, target)
        for rel, data in self.staged.items():
            if data is None:
                (self.root / rel).unlink(missing_ok=True)
        self.staged.clear()
