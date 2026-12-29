"""One change at a time: a lock file in the plant folder."""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

LOCK = ".schemantics.lock"
STALE_SECONDS = 600


class PlantBusy(Exception):
    def __str__(self) -> str:
        return "Another change is in progress"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@contextmanager
def plant_lock(root: Path):
    path = Path(root) / LOCK
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                info = json.loads(path.read_text() or "{}")
            except (OSError, ValueError):
                info = {}
            stale = time.time() - info.get("time", 0) > STALE_SECONDS and not _alive(info.get("pid", -1))
            if not stale:
                raise PlantBusy() from None
            path.unlink(missing_ok=True)
    else:
        raise PlantBusy()
    with os.fdopen(fd, "w") as f:
        json.dump({"pid": os.getpid(), "time": time.time()}, f)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
