<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
  <img alt="Schemantics: change P&IDs in plain words" src="docs/assets/banner-light.svg" width="100%">
</picture>

# schemantics-skills

[![Try it: schemantics.ai](docs/assets/try-schemantics.svg)](https://schemantics.ai/console?utm_source=github&utm_medium=readme&utm_campaign=schemantics-skills&utm_content=try-it)

A Claude Code plugin for version control and visualisation of MOC (management of change) on P&IDs.

Load a P&ID from a DEXPI 2.0.1 file or a scanned drawing, change it by telling Claude what you want, save numbered revisions, review every change on the drawing, in 3D and in the engineering lists, and export valid DEXPI.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/viewer-dark.png">
  <img alt="The Schemantics viewer: a new valve V-120 marked in red on the drawing, with the list of changes and the revision table beside it" src="docs/assets/viewer-light.png" width="100%">
</picture>

<sub>A new valve, V-120, marked in red before it is saved as Rev 1. Drawing: DEXPI reference P&ID, © DEXPI Initiative, CC BY 4.0.</sub>

## What you get

- **Import:** DEXPI 2.0.1 XML (graphics kept as drawn), or PDFs and scans read by Claude.
- **Safe changes:** Claude edits the plant only through checked commands (insert a valve, add an instrument, draw a trip signal, retag, move, remove). Every change is validated before it is saved, and can be discarded.
- **Revisions:** Rev 0, 1, 2… per drawing, each with a description. Click a revision to see what it changed.
- **Viewer:** the drawing with changes marked in red, Topology and Plant 3D views, and the line list, instrument index, valve list and cause and effect, with every changed row marked. A chat box sends change requests to your own Claude Code.
- **Export:** DEXPI 2.0.1, checked against the official schema; an unchanged drawing exports byte for byte as it came in.

Everything runs on your computer. No API keys: the chat box uses your own Claude Code sign-in.

**Where it runs:** Claude Code on macOS or Linux; Windows is not tested yet. The plugin ships a local command-line tool and a local viewer, so install it in Claude Code from this repository (below). It can't be installed in Claude on the web or in Cowork.

**Your data:** plant files, drawings and revisions stay in the plant folder you choose. The viewer listens only on this computer (`127.0.0.1`) and needs a per-session token. On first run and after each update, uv downloads the tool's pinned Python packages from PyPI (and Python 3.12 if it is missing). Apart from that, the plugin sends nothing to other services: the only thing that leaves your computer is what Claude Code sends to Claude, including any drawing Claude reads for you, as with any Claude Code work.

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

Then, in the viewer's chat box: "Insert a ball valve V-120 after HV4750.01". Review the change, marked in red on the drawing, and click **Save as revision**.

## Skills

| Skill | What it does |
|---|---|
| `plant-import` | Brings a P&ID into the plant: DEXPI 2.0.1, or a PDF or scan that Claude reads (reader adapted from pid-to-kg, MIT) |
| `plant-moc` | Makes, reviews, discards and saves changes; exports DEXPI |
| `plant-view` | Opens the local viewer with the chat box |

## Status

Early version ([what's new](CHANGELOG.md)). DEXPI 1.3/1.4 import and re-importing a newer issue of an existing drawing are not supported yet.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE) for third-party material.

## Stars

[![GitHub stars](https://img.shields.io/github/stars/trillion-labs/schemantics-skills?style=social)](https://github.com/trillion-labs/schemantics-skills/stargazers)

[![Star history](https://api.star-history.com/svg?repos=trillion-labs/schemantics-skills&type=Date)](https://star-history.com/#trillion-labs/schemantics-skills&Date)
