"""read: prepare a PDF or scan for Claude to read (probe, render tiles, text hints, zoomed crops)."""

from __future__ import annotations

import argparse

from ..cli import register

STEPS = {
    "probe": "schemantics_skills.reader._cli_probe_pdf",
    "render": "schemantics_skills.reader._cli_render_pages",
    "hints": "schemantics_skills.reader._cli_make_hints",
    "crop": "schemantics_skills.reader._cli_crop",
}


def _cfg(p):
    p.add_argument(
        "step", choices=sorted(STEPS), help="probe a PDF, render pages to tiles, collect text hints, or crop"
    )
    p.add_argument("rest", nargs=argparse.REMAINDER, help="arguments for that step (see: schemantics read <step> -h)")


@register("read", _cfg)
def cmd_read(args) -> int:
    import importlib

    return importlib.import_module(STEPS[args.step]).main(args.rest) or 0
