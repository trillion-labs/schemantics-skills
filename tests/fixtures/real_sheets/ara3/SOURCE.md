Read of a real hand-drawn P&ID, used as a test fixture (no image is stored here).

- Sheet: Reactor Building Main Gas Loop Mechanical Flow Sheet No. 1, dwg 880-AREA/GCRE-608-P9, rev 12. Gas Cooled Reactor Experiment, Idaho; Aerojet-General for the US Atomic Energy Commission, 1957.
- Source: Historic American Engineering Record, HAER ID-33-D-157, Library of Congress. Public domain. Credit: "Historic American Engineering Record, Library of Congress".
- `extract/page_01.json`: the page file written while reading the sheet with `schemantics read` (Claude reading the scan, tile by tile). It records equipment, instrument bubbles, the main gas-loop pipes and two off-page connectors. Small utility lines and signal lines were not traced.

The tests replay import, Check, a change and export on this read. They never run the model, so a better reader does not change them; replace this file on purpose to update them.
