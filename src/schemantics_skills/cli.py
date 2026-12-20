"""Command-line front door. Each later module registers its subcommand in SUBCOMMANDS."""

from __future__ import annotations

import argparse
from typing import Callable

from . import __version__

SUBCOMMANDS: dict[str, tuple[Callable[[argparse.ArgumentParser], None], Callable[[argparse.Namespace], int]]] = {}


def register(name: str, configure: Callable[[argparse.ArgumentParser], None]):
    """Decorator: register a subcommand handler with an argument-configuring function."""

    def wrap(handler: Callable[[argparse.Namespace], int]):
        SUBCOMMANDS[name] = (configure, handler)
        return handler

    return wrap


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="schemantics-skills", description="P&ID plant model tools.")
    parser.add_argument("--version", action="version", version=f"schemantics-skills {__version__}")
    sub = parser.add_subparsers(dest="command")
    for name, (configure, handler) in sorted(SUBCOMMANDS.items()):
        p = sub.add_parser(name)
        configure(p)
        p.set_defaults(_handler=handler)
    return parser


def main(argv: list[str] | None = None) -> int:
    _load_commands()
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "_handler", None)
    if handler is None:
        parser.print_help()
        return 0
    try:
        return handler(args)
    except Exception as e:  # review I8: one plain sentence for the engineer, details on stderr for Claude
        return _explain(e)


def _explain(e: Exception) -> int:
    import sys

    from schemantics_draw.errors import plain_message

    msg = plain_message(e)
    print(msg)
    print(f"details: {type(e).__name__}: {e}", file=sys.stderr)
    return 1


def _load_commands() -> None:
    """Import modules that register subcommands (added by later tasks)."""
    for mod in ("schemantics_skills.commands",):
        try:
            __import__(mod)
        except ModuleNotFoundError as e:
            if e.name != mod:
                raise


if __name__ == "__main__":
    raise SystemExit(main())
