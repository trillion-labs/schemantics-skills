"""view: open the local plant viewer with the chat box."""

from __future__ import annotations

import argparse
import json
import time
import webbrowser
from pathlib import Path

from ..cli import register
from ..serve import serve
from ..strings import say


def _cfg(p):
    p.add_argument("--root", default=".")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-browser", action="store_true", help="only print the address")
    p.add_argument("--agent", help=argparse.SUPPRESS)  # JSON list; tests swap in a stub agent


@register("view", _cfg)
def cmd_view(args) -> int:
    srv = serve(Path(args.root), port=args.port, agent_cmd=json.loads(args.agent) if args.agent else None)
    print(say("viewer_open", url=srv.url), flush=True)
    if not args.no_browser:
        webbrowser.open(srv.url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.close()
    return 0
