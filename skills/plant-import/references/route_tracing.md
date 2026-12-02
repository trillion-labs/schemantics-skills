# Route tracing (added to pid-to-kg's extraction procedure)

pid-to-kg records which items a pipe connects. To redraw a sheet as DEXPI graphics we also need where the pipe runs.

**Rule.** For each line, also record its route: the corner points of the drawn pipe, in flow order, as normalized [x, y] pairs, including both ends. Read them from the tile grid; ±0.01 accuracy is enough. Leave a line out if it can't be followed.

**Where.** pid-to-kg's page schema does not allow extra fields on a line, so its build fails if `route` is written into `extract/page_NN.json`. Write the routes beside it instead, in `<work>/routes/page_NN.json` (same `NN`), keyed by line id. `schemantics import-pidkg` reads that file.

- Coordinates are normalized to the whole sheet: x from the left edge, y from the top edge, both 0–1 (the same frame as `bbox`).
- Only corners: a straight run between two items is two points.
- A line that leaves through an off-page connector ends at the connector's position.
- If you cannot follow the pipe with confidence, leave that line out of the routes file. Schemantics then draws the pipe with its own router; a wrong route is worse than none.

Example, `<work>/routes/page_01.json` for line `L3` of `extract/page_01.json`:

```json
{"routes": {"L3": [[0.31, 0.62], [0.31, 0.70], [0.55, 0.70]]}}
```
