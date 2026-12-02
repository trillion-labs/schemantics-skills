"""Fail if any installed (default + dev group) distribution is GPL or AGPL licensed.

The `test` group (pyDEXPI, AGPL) is not installed by a default `uv sync`, so it is not checked here.
"""

from __future__ import annotations

import re
import sys
from importlib.metadata import distributions

BAD = re.compile(r"(?<!L)(A?GPL|GNU (Affero )?General Public)", re.I)


def licence_text(dist) -> str:
    meta = dist.metadata
    parts = [meta.get("License-Expression") or "", meta.get("License") or ""]
    parts += [c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return " ".join(parts)


def main() -> int:
    bad = []
    for dist in distributions():
        name = dist.metadata["Name"]
        if name and name.lower() == "pydexpi":
            continue
        text = licence_text(dist)
        if BAD.search(text) and "LGPL" not in text and "Lesser" not in text:
            bad.append(f"{name}: {text[:80]}")
    for line in bad:
        print("GPL/AGPL dependency:", line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
