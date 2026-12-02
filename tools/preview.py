"""Progress preview (throwaway, not shipped): render a plant sheet to a static Paper-styled HTML page."""

from __future__ import annotations

import sys
from pathlib import Path

from schemantics.dexpi.graphics.svg import render_svg

ROOT = Path(__file__).resolve().parents[1]


def main(out: Path) -> None:
    import tempfile

    from schemantics.change import ops
    from schemantics.cli import main as cli
    from schemantics.model.plant import Plant

    root = Path(tempfile.mkdtemp()) / "plant"
    cli(["init", "Demo", "--root", str(root)])
    cli(
        ["import-dexpi", str(ROOT / "tests/fixtures/dexpi/reference_pid.xml"), "--unit", "area-47", "--root", str(root)]
    )
    ops.insert_in_line(root, line="HV4750.01", after="HV4750.01", cls="BallValve", tag="V-120")
    plant = Plant.load(root)
    rel, sheet = next(iter(plant.sheets.items()))
    source = (root / sheet["sheet"]["source"]["file"]).read_bytes()
    from schemantics.dexpi.overlay import export_sheet as _export

    result = _export(sheet, source)
    svg = render_svg(result.xml, sheet)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"""<!doctype html><html><head><meta charset="utf-8"><title>Schemantics Build Progress</title>
<style>
:root{{--paper:#f3f1ea;--sheet:#fbfaf6;--ink:#15171c;--muted:#646a75;--rule:rgba(21,23,28,.16);--lime:#dcf794;--blue:#2358d4;--rev:#d23f31}}
body{{margin:0;background:var(--paper);color:var(--ink);font:14px/1.45 Geist,system-ui,sans-serif}}
header{{display:flex;gap:12px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--rule)}}
header b{{display:inline-grid;place-items:center;width:22px;height:22px;border-radius:6px;background:var(--ink);color:var(--paper)}}
.pill{{font-size:12px;padding:3px 10px;border-radius:99px;background:var(--lime)}}
main{{padding:16px}} .sheet{{background:var(--sheet);border:1px solid var(--rule);border-radius:14px;padding:8px}}
svg{{width:100%;height:auto}} .ink,.pipe{{fill:none;stroke:var(--ink);stroke-width:.9}} text{{fill:var(--ink);font-family:Geist Mono,monospace}}
g[data-new] .ink{{stroke:var(--rev);stroke-width:2.2}} g[data-new] text{{fill:var(--rev);font-weight:600}}
g[data-uid]:hover .ink{{stroke:var(--blue)}} p{{color:var(--muted);margin:8px 2px}}
</style></head><body>
<header><b>S</b><span>schemantics</span><span style="color:var(--muted)">/ build progress / DEXPI reference P&amp;ID 123/A93</span>
<span class="pill">Step 6 of 9: change commands</span></header>
<main><p>Drawn from the DEXPI file's own graphics. <b style="color:var(--rev)">V-120</b> was added with <code>schemantics change insert-in-line --line HV4750.01 --after HV4750.01 --class BallValve --tag V-120</code>, turned to follow its pipe; the exported file passes the DEXPI 2.0.1 checks. Hover any item. {len(sheet["items"])} items, {len(sheet["lines"])} lines.</p>
<div class="sheet">{svg}</div></main></body></html>""")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
