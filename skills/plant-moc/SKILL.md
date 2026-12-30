---
name: plant-moc
description: Make and record changes to a schemantics plant's P&IDs (management of change). Use when the user asks to add, insert, remove, retag, move or connect equipment, valves, instruments or signals on a drawing, to undo a change, to save a change as a new revision, or to compare what changed.
---

# Change a plant (MOC)

You work inside a plant folder (it has a `plant.yaml`). Pass `--root <plant folder>` if you are not in it.

**Speak in drawing terms.** Say drawing numbers, tags, revisions ("Rev 1"), "saved", "undo". Never mention files, folders or version-control words to the user.

## Edit

Change the plant **only** with `schemantics change …`. Run each `schemantics` command on its own (no `&&`, `;` or pipes): other commands are not allowed here, and `schemantics` creates any output folder it needs. Never edit plant files directly: these commands check the whole plant before saving and refuse anything that would break it. Tags can be written loosely (`xv 117` finds `XV-117`).

| To… | Run |
|---|---|
| Put a valve or fitting into a pipe | `schemantics change insert-in-line --line <line no. or a tag on the line> --after <tag> --class <DEXPI class> --tag <new tag> [--actuator pneumatic]` |
| Add equipment or an instrument | `schemantics change add-item --class <DEXPI class> --kind equipment\|piping_component\|instrument --tag <tag> --near <tag> [--location field\|control-room\|local-panel\|dcs\|plc\|sis] [--measures <tag>]` |
| The user confirms items read from the drawing | `schemantics change confirm <tag>... --by <their name>`, or `--all --sheet <drawing no.> --by <their name>`. Only with a name the user gives you; never confirm on your own judgement |
| The user says they checked part of the drawing, or that part can't be read | `schemantics change mark-area --bbox x0,y0,x1,y1 --state reviewed\|unreadable --by <their name> [--note <why>]`; `schemantics change unmark-area <id>` removes one |
| Add something the drawing shows but the read missed, where the user says it is drawn | add `--bbox x0,y0,x1,y1` (sheet fractions, 0..1) instead of `--near` to `add-item`, or to `insert-in-line` for a valve; `--sheet <drawing no.>` when the plant has several drawings |
| Draw a signal (trip, control, alarm…) | `schemantics change add-signal --from <tag> --to <tag> --purpose trip\|control\|alarm\|measurement\|status [--type electrical]` |
| Retag or set a value | `schemantics change set-attribute <tag> tag\|name\|size\|actuator\|fail_position\|normal_position\|location <value>` (or `attributes.<name>`) |
| Remove something | `schemantics change remove <tag>` (remove pipes connected to equipment first) |
| Nudge position | `schemantics change move <tag> --dx 0.02 --dy 0` (fractions of the sheet) |

Common classes: `BallValve`, `GateValve`, `GlobeValve`, `CheckValve`, `ButterflyValve`, `OperatedValve`, `Tank`, `CentrifugalPump`, `ProcessInstrumentationFunction`.

If a command says an item is unknown or ambiguous, ask the user which one they mean; do not guess. If it refuses a change, tell the user the reason in one sentence.

## Review, undo, save

- What changed since the last revision: `schemantics diff`. Add `--layout-free` to leave out moved items and redrawn pipes.
- Undo every unsaved change: `schemantics undo`.
- Check the plant like a compiler before saving: `schemantics check` (errors, warnings and notes; "new" marks what this change introduced). Tell the user about any new errors or warnings in plain words.
- Save as the next revision (Rev 0 → 1 → 2): `schemantics revise "<what this revision is for>"`. Do this only when the user asks to save or issue the change. If the change adds new errors, the save is refused and they are listed: tell the user what they are and offer to fix them. If the user wants to save anyway, ask for the reason and pass it on in their words: `schemantics revise "<what for>" --accept "<their reason>"`. It is kept with the revision. Never write or suggest the reason yourself. A team that saves drafts with known errors can switch this off for the plant (`schemantics change save-guardrail off`); do that only when the user asks for it, never to get a save through.
- A saved revision then moves through its life: issued for review → approved → issued for construction → installed and verified (as-built). Record a step only when the user says it happened: `schemantics set-status <drawing no.> --rev <n> --status approved|issued-for-construction|as-built --by "<name>" [--date YYYY-MM-DD] [--installed-by "<name>"]`. Always ask who approved, or who installed and who verified, and for installed the date; never fill in a name yourself. Going back to an earlier status needs `--reopen "<reason>"` with the user's reason. Marking a revision as-built makes the previous as-built revision superseded. Unsaved changes on that drawing must be saved or discarded first.
- Export the drawing as built (the installed and verified revision): `schemantics export <drawing no.> --as-built -o exports/<drawing no.>-as-built.xml`.
- If the user tells you their plant's tag rules, record them: `schemantics change tag-format instrument '[A-Z]{2,4}-\d{3}[A-Z]?'` (kinds: equipment, valve, instrument, line; a tag must fully match one pattern; `--clear` removes them). Check then warns `tag_format` for tags that break them. A pipe's size, service and class are read from line numbers like `8"-GNL-3-BB`. If the plant numbers its lines another way, name the parts so they can be read: `schemantics change tag-format line '(?P<size>\d+")-(?P<service>[A-Z]+)-\d{3}-(?P<number>\d{3})-(?P<class>[A-Z0-9]+)'`. Ask the user what each part means; do not guess.
- Check the plant: `schemantics validate`. Export a drawing: `schemantics export <drawing no.> -o exports/<drawing no.>.xml` (DEXPI 2.0.1; always into `exports/`, never over plant files).

## Schemantics

- For an editable CAD drawing (AutoCAD, BricsCAD, LibreCAD): `schemantics export <drawing no.> --format dxf -o exports/<drawing no.>.dxf`. It writes the DXF, a check list (`.check.csv`) and, for a scan, the scan as `.scan.png` on layer SCAN (switched off). Tell the user what the summary line says is left to check, and that a drawing read from a scan is a redraw with standard symbols, not a copy of the sheet.
- To move a drawing into Schemantics: `schemantics export <drawing no.> --format plantfile -o exports/<drawing no.>.plant.yaml`, then the user uploads that file in Schemantics (Plant models → Commit revision). Items Claude read from a scan arrive there as "proposed", for an engineer to confirm.
- To bring Schemantics review results back (confirmed, rejected, renamed or reclassified items): `schemantics import-plantfile <downloaded>.plant.yaml --drawing <drawing no.>`. Objects Schemantics added without a drawing position are listed, not drawn; add them with a change. Items missing from the file (rejecting an item in Schemantics deletes it there) are listed too, and stay in the plant: ask the user which ones to remove, never remove them yourself. The results are unsaved until the user saves a revision.

After a change, reply in one or two sentences: what changed, on which drawing, and that it is unsaved until they save it as a revision.
