"""view: open the Draw editor on one local plant workspace."""

from __future__ import annotations

import webbrowser
from pathlib import Path

from schemantics_draw.editor import EditorServer

from ..cli import register
from schemantics_draw.strings import say


def _cfg(p):
    p.add_argument("--root", default=".")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-browser", action="store_true", help="only print the address")


@register("view", _cfg)
def cmd_view(args) -> int:
    with EditorServer(Path(args.root), args.port, local_workspace=True) as server:
        url = server.origin + "/"
        print(say("viewer_open", url=url), flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
