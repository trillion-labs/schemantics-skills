---
name: plant-import
description: Import a P&ID into a schemantics plant so it can be revised, compared and exported as DEXPI. Use when the user gives a P&ID as a DEXPI 2.0.1 XML file, or as a PDF or scanned image, and wants to manage changes (MOC) on it, see it in the plant viewer, or export it to DEXPI.
---

# Import a P&ID

The plant lives in a folder with a `plant.yaml` index (create one with `schemantics init "<plant name>" --root <folder>` if the user has none). Every import is saved as **Rev 0 (as-built)** of each drawing.

Run `schemantics` from this plugin's `bin/` folder. Talk to the user in drawing terms (drawing numbers, tags, revisions), never in file or version-control terms.

## DEXPI XML (2.0.1)

```
schemantics import-dexpi <file.xml> --unit <unit-id> --root <plant>
```

The original file is kept unchanged next to the drawing; later exports reuse its graphics, so an unchanged drawing exports byte-identical. DEXPI 1.4 (Proteus) is not supported yet: tell the user so.

## PDF or scan

Claude reads the drawing; the plugin prepares it and checks what was read. Keep the work folder next to the plant, e.g. `work/<drawing>`.

**Ground rules:** only the P&ID pages; one plant per work folder; record only what is drawn (never invent tags, connections, loops or trips); anything unclear goes in with a lower `confidence` or into `unreadable`.

1. **Probe:** `schemantics read probe <file.pdf> --work <work> --plant-name "<plant>" [--pages 3-5]`. It sorts pages into vector or scanned, and writes `<work>/manifest.json`. Tell the user in one line what it found.
2. **Render:** `schemantics read render <work>`. It writes for each page an overview, an overview with the tile grid, and the tiles. Each tile (and each `read crop`) has a blue grid labelled in page coordinates, 0-1000 across and down: read every `bbox` and `route` point off these labels (value / 1000) instead of estimating it from the tile's position. Open `pages/page_NN/overview_grid.png` and check the text is upright; if not, re-render that page with `--pages N --rotation 90` (clockwise). Scans keep their colour. Prints marked up with highlighter or coloured pen (for example commissioning subsystem areas) read like clean ones: the marker colour is not part of the drawing, so read the linework and text under it. If render says a page has **small text** (often several drawings placed on one page), it has already zoomed in: read every tile, and give tags you are unsure of low confidence rather than guessing. If render finds coloured areas marked on the print (for example one colour per commissioning subsystem), it lists them in `pages/page_NN/markups.json`. Look at each area on the overview; when a subsystem name or number is written inside or next to it, put it in that area's `label` (leave it empty if none is written). On import, each item inside an area is recorded with that subsystem. Marks with `"source": "annotation"` were drawn in a PDF viewer and already carry their exact shape and, when the user wrote a note in the same colour, its label; leave those as they are.
3. **Hints:** `schemantics read hints <work>`. It collects printed text with positions (from the PDF's text, or OCR if installed via the `ocr` extra). They are hints only.
4. **Read each sheet:** write `<work>/extract/page_NN.json` following [references/extraction_procedure.md](references/extraction_procedure.md): overview, then every non-blank tile, then zoomed crops (`schemantics read crop <work> --page N --bbox x0 y0 x1 y1`). Use [references/kinds.md](references/kinds.md) for `kind`, [references/isa_5_1.md](references/isa_5_1.md) for instruments and [references/symbol_guide.md](references/symbol_guide.md) for symbols. Give each line its `route` ([references/route_tracing.md](references/route_tracing.md)); record printed valve positions and drawn trip lines.
5. **Import into the plant:**

   ```
   schemantics import-pages <work> --unit <unit> --drawing <original.pdf> --root <plant>
   ```

   It checks every page file first and names the first problem (page, field, why) without writing anything; fix it and run again. Each sheet becomes its own drawing at Rev 0. A pipe that continues to an item on another sheet ends at a boundary named after that item.

6. **Check:** `schemantics check --root <plant> --drawing <drawing no.>`. Everything read from a scan is listed as not confirmed until an engineer confirms it; go through the warnings with the user.

## Afterwards

Tell the user how many drawings and items were imported, anything recorded as unreadable or low confidence, and that they can open the viewer (plant-view skill) or start a change (plant-moc skill).
