"""Paths inside a plant folder."""

from __future__ import annotations

import os
from pathlib import Path


def inside_plant(root: Path, rel: str) -> Path:
    """The absolute path of `rel` under the plant folder; ValueError if it would leave the folder."""
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, rel))
    if not full.startswith(base + os.sep):
        raise ValueError(f"{rel} is outside the plant folder")
    return Path(full)
