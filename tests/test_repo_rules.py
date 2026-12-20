"""Repository rules as checks. These replace prose that used to live in AGENTS.md and REVIEW.md.

Each test names the rule it enforces in its failure message, so a failing run says what to do.
"""

from __future__ import annotations

import argparse
import ast
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from schemantics_skills.cli import _load_commands, build_parser
from schemantics_draw.dexpi.classes import qualified
from schemantics_draw.strings import BANNED

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "schemantics_skills"
SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))


def _py_files():
    return [p for p in sorted(SRC.rglob("*.py")) if "_vendor" not in p.parts]


def _calls(path: Path):
    """(function name, call name) for every call inside a function body."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                yield fn.name, node


def _file_write(node: ast.Call) -> str | None:
    f = node.func
    if isinstance(f, ast.Attribute):
        owner = f.value.id if isinstance(f.value, ast.Name) else ""
        if f.attr in {"write_text", "write_bytes", "unlink", "rmtree"}:
            return f.attr
        if owner == "os" and f.attr in {"replace", "rename", "remove"}:
            return f"os.{f.attr}"
        if owner == "shutil" and f.attr in {"copy", "copy2", "copyfile", "copytree", "move"}:
            return f"shutil.{f.attr}"
        if f.attr == "fdopen" or (owner == "" and f.attr == "open"):
            pass
        else:
            return None
    elif not (isinstance(f, ast.Name) and f.id == "open"):
        return None
    modes = [a for a in node.args[1:2]] + [k.value for k in node.keywords if k.arg == "mode"]
    mode = next((m.value for m in modes if isinstance(m, ast.Constant) and isinstance(m.value, str)), "r")
    return f"open({mode})" if set(mode) & set("wax+") else None


# Writes that are allowed outside ChangeSet, and why. Anything not listed here must stage through ChangeSet.
NOT_PLANT_FILES = {
    ("commands/dexpi_cmds.py", "cmd_export"): "export target, refused when it is a plant file (export_protected)",
    ("reader/_cli_make_hints.py", "main"): "reader work folder",
    ("reader/_cli_probe_pdf.py", "main"): "reader work folder",
    ("reader/_cli_render_pages.py", "main"): "reader work folder",
}


def test_plant_files_are_written_only_through_changeset():
    found = {}
    for path in _py_files():
        rel = path.relative_to(SRC).as_posix()
        for fn, node in _calls(path):
            if (what := _file_write(node)) is not None:
                found.setdefault((rel, fn), []).append(f"{what} line {node.lineno}")
    new = {k: v for k, v in found.items() if k not in NOT_PLANT_FILES}
    assert not new, (
        "Plant files are written only through ChangeSet (stage with cs.write, then commit). "
        f"If this target is not a plant file, add it to NOT_PLANT_FILES with the reason: {new}"
    )
    stale = set(NOT_PLANT_FILES) - set(found)
    assert not stale, f"Remove entries that no longer write files from NOT_PLANT_FILES: {sorted(stale)}"


def _literal_refusals() -> list[str]:
    out = set()
    for path in _py_files():
        for _, node in _calls(path):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
            if name == "ChangeRefused" and node.args and isinstance(node.args[0], ast.Constant | ast.JoinedStr):
                out.add(f"{path.relative_to(SRC)}:{node.lineno}")
    return sorted(out)


# Ratchet: lower it when you move one of these into strings/en.yaml; never raise it.
LITERAL_REFUSALS_MAX = 8


def test_new_refusal_messages_go_through_strings():
    found = _literal_refusals()
    assert len(found) <= LITERAL_REFUSALS_MAX, (
        "Engineer-facing refusal text goes in Draw strings and is raised with "
        f"ChangeRefused(say(...)); new literal messages: {found}"
    )


FILE_NAME = re.compile(r"\S+\.yaml\b")  # plant.yaml is a file name, not the word YAML


def _git_words(text: str) -> list[str]:
    return [m.group(0) for m in BANNED.finditer(FILE_NAME.sub("", text))]


def _all_parsers(parser: argparse.ArgumentParser):
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                yield from _all_parsers(child)


def test_cli_help_has_no_git_words():
    _load_commands()
    bad = []
    for p in _all_parsers(build_parser()):
        texts = [p.description or ""] + [a.help or "" for a in p._actions]
        texts += [str(c) for a in p._actions if a.choices and not isinstance(a.choices, dict) for c in a.choices]
        bad += [f"{p.prog}: {t}" for t in texts if _git_words(t)]
    assert not bad, f"Engineers read --help; never use git words there: {bad}"


# Quoted product UI labels in Schemantics (the web app) that are not ours to rename.
SKILL_WORDING_EXCEPTIONS = ("Commit revision",)


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_skills_tell_claude_no_git_words_to_say(skill):
    text = skill.read_text(encoding="utf-8").split("---", 2)[2]
    for ok in SKILL_WORDING_EXCEPTIONS:
        text = text.replace(ok, "")
    hits = _git_words(text)
    assert not hits, f"{skill.parent.name}: skill text Claude repeats to engineers uses git words {hits}"


def _skill_commands(text: str) -> list[str]:
    cmds = re.findall(r"`(schemantics [^`]+)`", text)
    cmds += re.findall(r"^\s*(schemantics \S.*)$", text, re.MULTILINE)
    return [c for c in cmds if "…" not in c]


def _concrete(cmd: str) -> list[str]:
    cmd = cmd.replace("\\|", "|")
    cmd = re.sub(r"\[[^\]]*\]", "", cmd)  # drop optional parts
    cmd = re.sub(r"([^\s|]+)(\|[^\s|]+)+", r"\1", cmd)  # first of a|b|c
    cmd = re.sub(r'"?<[^>]+>"?', "X", cmd)  # placeholders
    return shlex.split(cmd)[1:]


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_skill_commands_match_the_cli(skill):
    _load_commands()
    parser = build_parser()
    bad = []
    for cmd in _skill_commands(skill.read_text(encoding="utf-8")):
        try:
            parser.parse_args(_concrete(cmd))
        except SystemExit:
            bad.append(cmd)
    assert not bad, f"{skill.parent.name} documents commands the CLI rejects: {bad}"


def test_skill_class_names_are_dexpi_classes():
    bad = []
    for skill in SKILLS:
        text = skill.read_text(encoding="utf-8")
        for cls in re.findall(r"--class (?:<[^>]+>|`?)?([A-Z][A-Za-z]+)", text) + re.findall(
            r"`([A-Z][a-z]+(?:[A-Z][a-z]+)+)`", text
        ):
            if qualified(cls) is None:
                bad.append(f"{skill.parent.name}: {cls}")
    assert not bad, f"Not DEXPI 2.0.1 classes: {bad}"


BINARY = re.compile(r"\.(pdf|png|jpe?g|tiff?|bmp|gif|webp)$", re.IGNORECASE)
BINARY_DIRS = (".claude-plugin/", "examples/", "tests/fixtures/")


def test_no_drawings_or_scans_tracked_outside_allowed_folders():
    try:
        tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    bad = [f for f in tracked.splitlines() if BINARY.search(f) and not f.startswith(BINARY_DIRS)]
    assert not bad, (
        "Drawings and scans stay out of the repository unless their licence allows commercial use; "
        f"put cleared samples in examples/ or tests/fixtures/: {bad}"
    )
