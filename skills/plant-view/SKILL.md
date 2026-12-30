---
name: plant-view
description: Open the schemantics plant viewer in the browser: the P&ID drawing with changes marked in red and a revision triangle, the revision list, DEXPI export, and a chat box that sends change requests to Claude. Use when the user wants to see, review or work on a plant's drawings visually.
---

# Open the plant viewer

Start it from the plant folder (the one with `plant.yaml`):

```
schemantics view --root <plant folder>
```

It opens the browser at a private local address (only this computer can reach it) and keeps running; leave it running in the background and give the user the `Open:` link it prints if the browser did not open.

The viewer opens in **Topology** (the drawing lifted into 3D). What the user can do there:

- **Drawing:** pan by dragging, zoom with the mouse wheel, click an item to select it (shift-click for several). Changes since the last revision are circled in red with a Δ showing the next revision number.
- **Chat box:** type a change ("insert a ball valve V-120 after HV4750.01"). It runs Claude Code on this computer with the plant-moc skill; the drawing updates by itself. **Discard unsaved changes** reverts every change since the last revision, after asking.
- **Save as revision:** describe the revision and save; the drawing moves to the next revision number.
- **Check (✓ Check):** lists errors, warnings and notes for the plant (broken references, duplicate or missing tags, unconnected nozzles, open pipe ends, off-page flags without a partner, unconfirmed scan readings, trips that reach no valve), marks what the unsaved change introduced, and has Locate on each.
- **Play mode (▶ Play):** a connectivity walkthrough, not a process simulation. Flow is animated from sources (feeds, incoming off-page connectors, tanks) through open valves. Click a valve to open or close it, fire a trip to move its valves to their fail position, and "Run the same on Rev n" to see what behaves differently from the previous revision. Valves without a position on the drawing are treated as open, and are labelled "assumed open".
- **Import drawing:** the button under Sheets (or dropping a file on the viewer) imports a DEXPI 2.0.1 file as Rev 0. A PDF or scan is saved to the plant's `inbox/` and a request to import it is put in the chat box, because Claude has to read it (plant-import skill).
- **Export DEXPI:** downloads the drawing as a checked DEXPI 2.0.1 file.

The chat box uses the user's own Claude Code sign-in; no keys are needed. Claude Code runs in "don't ask" mode: it may read files and run `schemantics` commands, and everything else is refused.
