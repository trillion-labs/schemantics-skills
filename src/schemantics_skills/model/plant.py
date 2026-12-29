"""The plant: root index plus per-sheet files, loaded into memory."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import yaml

OBJECT_TYPES = ("items", "lines", "signals", "loops", "connectors", "boundaries")
TYPE_NAMES = {
    "items": "item",
    "lines": "line",
    "signals": "signal",
    "loops": "loop",
    "connectors": "connector",
    "boundaries": "boundary",
}
ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
INDEX = "plant.yaml"


class UnknownRef(LookupError):
    def __init__(self, ref: str):
        super().__init__(f"No item {ref} in this plant")
        self.ref = ref


class AmbiguousRef(LookupError):
    def __init__(self, ref: str, uids: list[str], drawings: list[str] | None = None):
        self.ref, self.uids, self.drawings = ref, uids, sorted(set(drawings or []))
        where = f" (on {', '.join(self.drawings)})" if self.drawings else ""
        super().__init__(f"{ref} matches {len(uids)} items{where}")


def normalize_tag(s: str) -> str:
    return re.sub(r"[-_/.\s]+", "-", s.strip()).upper()


def tag_key(s: str) -> str:
    """Matching key: case and separators ignored, so 'hv 4750.01' matches 'HV4750.01'."""
    return re.sub(r"[-_/.\s]+", "", s).upper()


def load_yaml(data: bytes | str) -> dict:
    return yaml.safe_load(data) or {}


def dump_yaml(obj: dict) -> str:
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=120)


@dataclass
class Plant:
    index: dict
    sheets: dict[str, dict] = field(default_factory=dict)
    root: Path | None = None

    @classmethod
    def load(cls, root: Path, overrides: dict[str, bytes | None] | None = None) -> "Plant":
        """Load from disk; `overrides` maps repo-relative paths to staged bytes (None = deleted)."""
        root = Path(root)
        overrides = overrides or {}

        def read(rel: str) -> bytes | None:
            if rel in overrides:
                return overrides[rel]
            p = root / rel
            return p.read_bytes() if p.exists() else None

        index_bytes = read(INDEX)
        index = load_yaml(index_bytes) if index_bytes is not None else {}
        sheets = {}
        for rel in sheet_paths(index):
            data = read(rel)
            if data is not None:
                sheets[rel] = load_yaml(data)
        return cls(index=index, sheets=sheets, root=root)

    def objects(self) -> Iterator[tuple[str, str, dict]]:
        for path, sheet in self.sheets.items():
            for t in OBJECT_TYPES:
                for obj in sheet.get(t) or []:
                    yield path, TYPE_NAMES[t], obj

    def by_uid(self) -> dict[str, tuple[str, str, dict]]:
        return {obj["uid"]: (path, t, obj) for path, t, obj in self.objects() if "uid" in obj}

    def resolve(self, ref: str) -> str:
        """A uid, a tag or line number written loosely, or `<drawing>:<tag>` when a tag is on several drawings."""
        ref = ref.strip()
        index = self.by_uid()
        if ULID_RE.match(ref) and ref in index:
            return ref
        drawing_of = {rel: s["sheet"]["drawing_number"] for rel, s in self.sheets.items()}
        only = None
        if ":" in ref:
            left, right = (x.strip() for x in ref.split(":", 1))
            match = [rel for rel, d in drawing_of.items() if tag_key(d) == tag_key(left)]
            if match:
                only, ref = set(match), right
        want = tag_key(ref)
        hits = [
            uid
            for uid, (rel, t, obj) in index.items()
            if (only is None or rel in only)
            and (
                (t == "item" and obj.get("tag") and tag_key(obj["tag"]) == want)
                or (t == "line" and obj.get("line_number") and tag_key(obj["line_number"]) == want)
            )
        ]
        if not hits:
            raise UnknownRef(ref)
        if len(hits) > 1:
            raise AmbiguousRef(ref, hits, [drawing_of.get(index[h][0], "") for h in hits])
        return hits[0]

    def dump_sheet(self, rel: str) -> str:
        return dump_yaml(self.sheets[rel])


def sheet_paths(index: dict) -> list[str]:
    return [s for unit in index.get("units") or [] for s in unit.get("sheets") or []]
