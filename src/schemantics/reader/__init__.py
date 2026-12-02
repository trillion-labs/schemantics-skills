"""Drawing reader: render PDF/scanned P&IDs for Claude to read, and the per-sheet extraction model.

Adapted from pid-to-kg (MIT, commit 97e27f66ec3a); maintained here as our own. Changes from upstream:
lines carry their drawn `route`; no graph building, invented loops or trips, or separate DEXPI exporter.
"""

EXTRACTION_SCHEMA_VERSION = "schemantics-page/1"
GRAPH_SCHEMA_VERSION = "1.0"
