# Route tracing

The page file records which items a pipe connects. To redraw a sheet as DEXPI graphics we also need where the pipe runs.

**Rule.** For each line, also record its route: the corner points of the drawn pipe, in flow order, as normalized [x, y] pairs, including both ends. Read them from the tile grid; ±0.01 accuracy is enough. Leave a line out if it can't be followed.

**Where.** Put `route` on the line in `extract/page_NN.json`. A separate `<work>/routes/page_NN.json` (`{"routes": {line id: points}}`) is also read, for page files written before routes were part of the format.

- Coordinates are normalized to the whole sheet: x from the left edge, y from the top edge, both 0–1 (the same frame as `bbox`).
- Only corners: a straight run between two items is two points.
- A line that leaves through an off-page connector ends at the connector's position.
- If you cannot follow the pipe with confidence, leave `route` out for that line. Schemantics then draws the pipe with its own router; a wrong route is worse than none.

Example, `<work>/routes/page_01.json` for line `L3` of `extract/page_01.json`:

```json
{"routes": {"L3": [[0.31, 0.62], [0.31, 0.70], [0.55, 0.70]]}}
```
