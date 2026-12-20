# schemantics-skills

A Claude Code plugin for version control and visualisation of MOC (management of change) on P&IDs.

Load a P&ID from a DEXPI 2.0.1 file or a scanned drawing, change it by telling Claude what you want, save numbered revisions, review every change on the drawing, in 3D and in the engineering lists, and export valid DEXPI.

## Standalone browser editor

The plugin serves the Draw editor that ships in the `schemantics-draw` wheel. Run:

```sh
./bin/schemantics editor --root /path/to/editor-data --port 8080
```

Open http://127.0.0.1:8080 and choose **Start drawing**. The editor saves on the server under a private browser cookie and offers DEXPI 2.0.1 downloads. The cookie lasts 30 days. Download drawings you want to keep outside that browser workspace.

For HTTPS hosting, pass `--origin https://your-editor.example` and proxy that origin to `127.0.0.1:8080`. Preserve the public `Host` and `Origin` headers, apply request rate limits at the proxy, and place `--root` on persistent private storage. The editor binds to loopback and has no account, payment, chat, or revision endpoints.

### Live sharing

In the standalone editor, choose **Share → Create edit link**. A link opens one drawing for editing
from another browser without an account. Peers see saved changes within about a second while the
tab is active. Different objects can be edited concurrently. If the same object has changed in
another browser, the editor displays the latest version and asks the user to review it before retrying.
Undo applies while your edit is the latest on that shared sheet.

Anyone holding the link can edit that drawing until the owner chooses **Revoke edit link**. The
link is stored under the editor data root and survives a server restart. For access from other
computers, run the editor with a public HTTPS origin as described above. The separate local-only
`--workspace` mode remains available for MCP and does not expose edit links.

## Author a drawing with MCP

Configure your MCP client to launch the local drawing server with stdio:

```sh
uv run --extra mcp schemantics draw-mcp --root /path/to/drawing-workspace
```

Use `list_symbols` to find supported symbols and ports, `create_drawing` to start a sheet, then
`edit_drawing` to place objects, connect ports, split a pipe with a T junction, edit waypoints,
add source or sink boundaries, and draw routed instrument signals or lines from process sensing locations.
Each batch can refer to earlier results by alias and is saved as
one undoable edit. Use `inspect_drawing` to verify endpoint IDs and `export_drawing` for SVG or DEXPI XML.

To open that same workspace for hand editing, run the loopback-only editor:

```sh
./bin/schemantics editor --workspace /path/to/drawing-workspace --port 8080
```

## What you get

- **Import:** DEXPI 2.0.1 XML (graphics kept as drawn), or PDFs and scans read by Claude.
- **Safe changes:** Claude edits the plant only through checked commands (insert a valve, add an instrument, draw a trip signal, retag, move, remove). Every change is validated before it is saved, and can be discarded.
- **Revisions:** Rev 0, 1, 2… per drawing, each with a description. Click a revision to see what it changed.
- **Editor:** `schemantics view --root <plant>` opens the Draw editor on that plant folder.
- **Export:** DEXPI 2.0.1, checked against the official schema; an unchanged drawing exports byte for byte as it came in.

Everything runs on your computer. No API keys.

**Where it runs:** Claude Code on macOS or Linux; Windows is not tested yet. The plugin ships a local command-line tool and the Draw editor, so install it in Claude Code from this repository (below). It can't be installed in Claude on the web or in Cowork.

**Your data:** plant files, drawings and revisions stay in the plant folder you choose. The editor listens only on this computer (`127.0.0.1`). On first run and after each update, uv downloads the tool's pinned Python packages from PyPI (and Python 3.12 if it is missing). Apart from that, the plugin sends nothing to other services: the only thing that leaves your computer is what Claude Code sends to Claude, including any drawing Claude reads for you, as with any Claude Code work.

## Install

Requires [Claude Code](https://claude.com/claude-code) and [uv](https://docs.astral.sh/uv/).

In Claude Code:

```text
/plugin marketplace add trillion-labs/schemantics-skills
/plugin install schemantics-skills@schemantics-skills
```

To try the example below, also clone the repository:

```bash
git clone https://github.com/trillion-labs/schemantics-skills.git
cd schemantics-skills
```

## Quick start

Ask Claude in plain words, or run the commands yourself. This uses the example drawing in [`examples/`](examples/), the official DEXPI reference P&ID:

```bash
schemantics init "Demo plant" --root demo-plant
schemantics import-dexpi examples/dexpi-reference-pid.xml --unit area-47 --root demo-plant
schemantics view --root demo-plant
```

Then ask Claude to change the drawing, for example: "Insert a ball valve V-120 after HV4750.01". Review the drawing in the editor, then save a revision when you want to keep the change.

## Skills

| Skill | What it does |
|---|---|
| `plant-import` | Brings a P&ID into the plant: DEXPI 2.0.1, or a PDF or scan that Claude reads (reader adapted from pid-to-kg, MIT) |
| `plant-moc` | Makes, reviews, discards and saves changes; exports DEXPI |
| `plant-view` | Opens the Draw editor on the plant folder |

## Status

Early version. DEXPI 1.3/1.4 import and re-importing a newer issue of an existing drawing are not supported yet.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for third-party material.

## Stars

[![GitHub stars](https://img.shields.io/github/stars/trillion-labs/schemantics-skills?style=social)](https://github.com/trillion-labs/schemantics-skills/stargazers)

[![Star history](https://api.star-history.com/svg?repos=trillion-labs/schemantics-skills&type=Date)](https://star-history.com/#trillion-labs/schemantics-skills&Date)
