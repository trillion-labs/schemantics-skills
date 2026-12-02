"""Guard for original DEXPI files: they must never change after import."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

STORE = ".schemantics/sources.json"


class SourceModified(Exception):
    def __init__(self, path: str):
        super().__init__(f"The original DEXPI file {path} was changed; restore it before making changes")
        self.path = path


def _load(root: Path) -> dict[str, str]:
    p = Path(root) / STORE
    return json.loads(p.read_text()) if p.exists() else {}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def source_hashes_after(root: Path, rel: str, data: bytes) -> bytes:
    """Return the new store content after recording `rel` with `data` (for use inside a ChangeSet)."""
    store = _load(root)
    store[rel] = hashlib.sha256(data).hexdigest()
    return (json.dumps(store, indent=1, sort_keys=True) + "\n").encode()


def record_source(root: Path, rel: str) -> None:
    root = Path(root)
    store = root / STORE
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_bytes(source_hashes_after(root, rel, (root / rel).read_bytes()))


def check_sources(root: Path) -> None:
    root = Path(root)
    for rel, digest in _load(root).items():
        p = root / rel
        if not p.exists() or _sha(p) != digest:
            raise SourceModified(rel)
