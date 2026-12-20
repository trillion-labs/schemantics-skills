---
name: plant-moc
description: Make and record changes to a schemantics plant's P&IDs (management of change). Use when the user asks to add, insert, remove, retag, move or connect equipment, valves, instruments or signals on a drawing, to undo a change, to save a change as a new revision, or to compare what changed.
---

# Change a plant (MOC)

Work in the plant folder (it has `plant.yaml`) or pass `--root <plant folder>`. Speak in drawing numbers, tags and revisions.

| To… | Run |
|---|---|
| Put a valve or fitting into a pipe | `schemantics change insert-in-line --line <line no. or a tag on the line> --after <tag> --class <DEXPI class> --tag <new tag> [--actuator pneumatic]` |
| Add equipment or an instrument | `schemantics change add-item --class <DEXPI class> --kind equipment\|piping_component\|instrument --tag <tag> --near <tag>` |
| Draw a signal | `schemantics change add-signal --from <tag> --to <tag> --purpose trip\|control\|alarm\|measurement\|status` |
| Retag or set a value | `schemantics change set-attribute <tag> tag\|name\|size\|actuator\|fail_position\|normal_position\|location <value>` |
| Remove / nudge | `schemantics change remove <tag>`, `schemantics change move <tag> --dx 0.02 --dy 0` |
| Review, undo, check | `schemantics diff`, `schemantics undo`, `schemantics check` |
| Save as the next revision | `schemantics revise "<what it is for>"`, only when the user asks to save |

If an item is unknown or ambiguous, ask which one they mean; never guess. Report refusals and new check errors or warnings in one plain sentence. After a change, say what changed, on which drawing, and that it is unsaved until saved as a revision.
