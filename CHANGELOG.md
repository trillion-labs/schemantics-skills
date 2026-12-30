# Changelog

## Unreleased

- **Fixed: a DEXPI drawing could not be exported after removing a valve or other item on a pipe.** The export now closes the gap: the pipes on its two sides become one, in the data and as drawn, and a valve's actuator goes with it.
- **New errors need a reason before saving.** `schemantics revise` refuses to save a change that adds errors since the last revision and lists them. `--accept "<reason>"` saves anyway; the reason and the errors stay with the revision and show in the export report. The viewer lists the errors in the side panel with a box for the reason. `schemantics change save-guardrail off` switches this off for a plant.
- **Items deleted in Schemantics no longer go unnoticed.** `schemantics import-plantfile` lists the drawing's items that are not in the file, so an engineer can decide which to remove. Nothing is removed by the import.
- **Fixed: a plant file with rejected items was refused by Schemantics.** `schemantics export --format plantfile` now leaves rejected items out, with their nozzles and the pipe connections that ended on them, and says which. The plant itself is unchanged.
- **Size and piping class along a pipe.** Check warns when connected pipes change class with no spec break marked, when a valve is larger than its pipe, when a reducer's sizes don't match the pipes beside it, and when a branch is larger than the pipe it comes off. Sizes in inches and DN are compared; missing or unclear ones are skipped. Spec-break markers are now read from DEXPI files and scans.
- **Size, service and class from line numbers.** A line numbered `8"-GNL-3-BB` now gets size 8", service GNL and class BB on import, unless the drawing gives them itself. A plant with another form names the parts once with `schemantics change tag-format line`, and its lines are read again. Check notes `line_number_format` list numbers that can't be read, often misreads on a scan.
- **Who approved it, in the plant file too.** `schemantics export --format plantfile` now carries the revision's status, approvals, installation date, installer and verifier. An export with unsaved changes is marked `unsaved` and names no approver, in the file and in the export report.
- **DEXPI files without a drawing.** Importing a DEXPI file that holds only plant data now says so and what to do, instead of "Something went wrong". A file with an empty drawing is refused too; before, all its items landed in one corner.
- **Export to CAD.** `schemantics export <drawing> --format dxf` writes an editable DXF (mm): one layer per kind (equipment, piping, instruments, signals, labels), prefixed with the item's marked subsystem; tags as text. What to check is marked on it: numbered clouds on `CHECK-UNSURE` round items read with low confidence and not yet confirmed, and on `CHECK-NOT-REDRAWN` over areas marked unreadable, with the same numbers in a `.check.csv` beside it and a summary line per sheet. A scanned sheet's scan goes underneath on layer `SCAN`, switched off.
- **Exact positions.** Tiles and crops carry a faint blue grid labelled in page coordinates (0-1000 across and down), so item boxes and pipe routes are read off the image instead of estimated. `page.png`, the blank-tile check and text hints use the clean image; `--no-grid` turns it off.
- **Markup drawn in a PDF viewer.** Traced lines, circles and boxes added as PDF annotations are read straight from the file with their exact shape and colour, and a text note of the same colour becomes the subsystem's name. On import, items inside a circle or box, or on a traced line, get that subsystem.
- **Marked subsystems.** Coloured areas drawn on a print (for example one colour per commissioning subsystem) are found when the drawing is rendered. Each item inside one is imported with that subsystem's colour and the label written next to it; Check says how many items are in marked subsystems and how many in none, and the item card in review shows it.
- **Valves on no line.** A valve or fitting drawn on no pipe (a root valve, a future stub) now imports; Check warns `not_on_line` and names it by tag, printed name or type, never an internal id. Before, the import was refused.
- A line end written as `{"item": id}` in a page extraction imports like a plain id instead of failing.
- **Small text on scans.** Text size is now measured on the scan itself, not only on a small preview, so pages with small text (for example several drawings placed on one page) are rendered larger, up to 16000 px, and render says when a page has small text. Before, such a page could stay at its original size with text a few pixels tall.
- **Marked-up prints.** Scans keep their colour, and highlighter or coloured pen no longer makes parts of a drawing look blank. Before, a broad highlight could hide most of a sheet from reading (on a test sheet, 77 of 116 tags sat on tiles that were skipped).
- **Coloured linework.** Thin coloured lines and text (red title blocks, blue or green CAD layers, pen redlines) count as drawing again. Only broad marker strokes are set aside, so a sheet drawn in colour no longer loses tiles as blank.
- **Review in the viewer.** A Review button lists what was read from a scan, lowest confidence first, with how far the review has got. Confirm or fix items from the list or by clicking them on the drawing (J/K, C, F), drag on the drawing to mark an area reviewed or unreadable or to add a missed item there, and Space+drag to move around. Each confirmation records the reviewer's name.
- **Mark what was checked.** `schemantics change mark-area --state reviewed|unreadable --by <name>` records areas of a drawing an engineer reviewed or couldn't read. Check notes how much of each drawing is marked reviewed and warns about every unreadable area.
- **Confirm what was read.** `schemantics change confirm <tag>... --by <name>` (or `--all --sheet <drawing>`) records that an engineer checked items read from a drawing, with their name and the time; Check stops listing them as unconfirmed.
- **Add what the read missed, where it is drawn.** `change add-item --bbox x0,y0,x1,y1` places an instrument or equipment exactly at a box on the scan, and `change insert-in-line --bbox` does the same for a valve on its pipe. Items added this way are marked as entered by hand, so Check never lists them as unconfirmed.
- **Your plant's own tag format.** `schemantics change tag-format <kind> <pattern>...` records the plant's tag rules (equipment, valve, instrument, line) in `plant.yaml`; Check warns `tag_format` for tags and line numbers that follow none of them, and `validate` reports a pattern that doesn't compile.
- **Check catches broken trips and loops.** A change that leaves a trip reaching fewer valves or equipment than before is an error (`interlock_broken`), and so is a change that takes a loop's sensor, controller or final element away without a replacement (`loop_broken`).
- A trip that stops a pump, motor or other equipment no longer warns `trip_without_target`.
- `schemantics diff --layout-free` leaves out moved items, redrawn pipe routes and drawing files, so only changes to the plant itself show.
- **Check says what a scanned drawing's read contains** (instruments, valves, lines, sizes, signal lines), and warns when no signal lines or no pipe sizes were read, since trip, loop and size checks can't run without them.

## 0.2.1 (2026-12-07)

- **Revision lifecycle.** A revision now moves from issued for review to approved, issued for construction and as-built (installed and verified), recording who and when at each step (`schemantics set-status`, or the viewer's revision panel). The previous as-built revision becomes superseded. Going back needs a reason.
- **As-built view and export.** The viewer shows which revision is as-built and can draw it; `schemantics export --as-built` writes that revision, and every export names its revision and status.
- **Check** lists revisions approved but not yet installed.
- **Scanned and PDF drawings look right.** Pipes are drawn, the original page shows behind the drawing, instrument tags sit inside their bubbles, and new valves are placed between their neighbours.
- **Changes are marked in red on the items themselves**, per drawing, instead of a cloud around them; unsaved changes show on the drawing they belong to.

## 0.2.0

- First public release.
