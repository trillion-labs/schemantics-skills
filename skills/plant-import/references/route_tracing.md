# Route tracing (added to pid-to-kg's extraction procedure)

pid-to-kg records which items a pipe connects. To redraw a sheet as DEXPI graphics we also need where the pipe runs.

**Rule.** For each line, also record `route`: the corner points of the drawn pipe, in flow order, as normalized [x, y] pairs, including both ends. Read them from the tile grid; ±0.01 accuracy is enough. Omit `route` if the line can't be followed.

- Coordinates are normalized to the whole sheet: x from the left edge, y from the top edge, both 0–1 (the same frame as `bbox`).
- Only corners: a straight run between two items is two points.
- A line that leaves through an off-page connector ends at the connector's position.
- If you cannot follow the pipe with confidence, leave `route` out. Schemantics then draws the pipe with its own router; a wrong route is worse than none.

Example:

```json
{"id": "L3", "from": "P-101", "to": "FV-101", "path": ["FT-101"],
 "route": [[0.31, 0.62], [0.31, 0.70], [0.55, 0.70]]}
```
