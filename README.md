# schemantics-skills

A Claude Code plugin for version control and visualisation of MOC (management of change) on P&IDs.

Load a P&ID from a DEXPI 2.0.1 file or a scanned drawing, change it by telling Claude what you want, save numbered revisions, review every change on the drawing, in 3D and in the engineering lists, and export valid DEXPI.

## What you get

- **Import:** DEXPI 2.0.1 XML (graphics kept as drawn), or PDFs and scans read by Claude.
- **Safe changes:** Claude edits the plant only through checked commands (insert a valve, add an instrument, draw a trip signal, retag, move, remove). Every change is validated before it is saved, and can be discarded.
- **Revisions:** Rev 0, 1, 2… per drawing, each with a description. Click a revision to see what it changed.
- **Viewer:** the drawing with revision clouds, Topology and Plant 3D views, and the line list, instrument index, valve list and cause and effect, with every changed row marked. A chat box sends change requests to your own Claude Code.
- **Export:** DEXPI 2.0.1, checked against the official schema; an unchanged drawing exports byte for byte as it came in.

Everything runs on your computer. No API keys: the chat box uses your own Claude Code sign-in.

**Where it runs:** Claude Code on macOS, Linux or Windows. The skills drive a local command-line tool and a local viewer, so the plugin does not work in Claude on the web or in Cowork.

**Your data:** plant files, drawings and revisions stay in the plant folder you choose. The viewer listens only on this computer (`127.0.0.1`) and needs a per-session token. The plugin sends nothing to other services; the only thing that leaves your computer is what your own Claude Code session sends to Claude, as with any Claude Code work.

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

Then, in the viewer's chat box: "Insert a ball valve V-120 after HV4750.01". Review the cloud on the drawing, and click **Save as revision**.

## Skills

| Skill | What it does |
|---|---|
| `plant-import` | Brings a P&ID into the plant: DEXPI 2.0.1, or a PDF or scan that Claude reads (reader adapted from pid-to-kg, MIT) |
| `plant-moc` | Makes, reviews, discards and saves changes; exports DEXPI |
| `plant-view` | Opens the local viewer with the chat box |

## Status

Early version. DEXPI 1.3/1.4 import and re-importing a newer issue of an existing drawing are not supported yet.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for third-party material.
