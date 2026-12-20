"""Run the Draw browser editor."""

import sys
from pathlib import Path

from schemantics_draw.editor import EditorServer

from ..cli import register
from ..strings import say


def _cfg(parser):
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--root", help="directory for private browser workspaces")
    mode.add_argument("--workspace", help="open one local drawing workspace shared with the agent")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--origin", help="public HTTPS origin when served behind a reverse proxy")


@register("editor", _cfg)
def cmd_editor(args) -> int:
    if args.origin and args.workspace:
        print(say("editor_shared_local_only"), file=sys.stderr)
        return 1
    with EditorServer(
        Path(args.root or args.workspace), args.port, args.origin, local_workspace=bool(args.workspace)
    ) as server:
        print(say("viewer_open", url=server.origin + "/"), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _cfg_mcp(parser):
    parser.add_argument("--root", required=True, help="directory of the authored drawing workspace")


@register("draw-mcp", _cfg_mcp)
def cmd_draw_mcp(args) -> int:
    try:
        from schemantics_draw.draw_mcp import drawing_server
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        print(say("draw_mcp_install"), file=sys.stderr)
        return 1
    drawing_server(Path(args.root)).run(transport="stdio")
    return 0
