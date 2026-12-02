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

Schemantics reads drawings with the open-source **pid-to-kg** skill (MIT), then converts its result.

1. **Get pid-to-kg** if it is not already there: `git clone https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph ~/.cache/schemantics/pid-to-kg` and `git -C ~/.cache/schemantics/pid-to-kg checkout 97e27f66ec3a`. Install its requirements as its SKILL.md says.
2. **Follow pid-to-kg's workflow** (its `skills/pid-to-kg/SKILL.md`): probe → render → orient → hints → extract → build → QA loop, with its ground rules (only P&ID pages, one plant per work folder, record only what is drawn).
3. **While extracting each sheet**, apply the extra rule in [references/route_tracing.md](references/route_tracing.md): record each line's route in `<work>/routes/page_NN.json` (not in the page file: pid-to-kg's build rejects it there).
4. **Convert into the plant:**

   ```
   schemantics import-pidkg <work> --unit <unit-id> --drawing <original.pdf> --root <plant>
   ```

   Each sheet becomes its own drawing at Rev 0. A pipe that continues to an item on another sheet ends at a boundary named after that item. Control loops and trips that pid-to-kg inferred but that are not drawn are left out on purpose.

5. **Check:** `schemantics validate --root <plant>`. If a sheet had nothing readable, the command says so and writes nothing; tell the user which sheet.

## Afterwards

Tell the user how many drawings and items were imported, anything recorded as unreadable or low confidence, and that they can open the viewer (plant-view skill) or start a change (plant-moc skill).
