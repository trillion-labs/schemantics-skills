"""Engineer-facing text. Never use git vocabulary here (checked by tests)."""

from __future__ import annotations

import re
from functools import lru_cache
from importlib import resources

import yaml

BANNED = re.compile(r"\b(branch(es)?|commit(s|ted)?|merge[sd]?|pull request|PR|YAML)\b", re.I)


@lru_cache(maxsize=None)
def load_strings(lang: str = "en") -> dict[str, str]:
    return yaml.safe_load((resources.files("schemantics_skills.strings") / f"{lang}.yaml").read_text())


def say(key: str, **kw) -> str:
    return load_strings()[key].format(**kw)
