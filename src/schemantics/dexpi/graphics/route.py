"""Orthogonal auto-routing between two points around item boxes (normalized coordinates)."""

from __future__ import annotations

import heapq

GRID = 400
PAD = 0.005
BEND = 0.05


def auto_route(
    start: tuple[float, float], end: tuple[float, float], obstacles: list[list[float]]
) -> list[tuple[float, float]]:
    def cell(p):
        return round(p[0] * GRID), round(p[1] * GRID)

    def blocked(c):
        x, y = c[0] / GRID, c[1] / GRID
        return any(b[0] - PAD < x < b[2] + PAD and b[1] - PAD < y < b[3] + PAD for b in obstacles)

    s, e = cell(start), cell(end)
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
    best = {(s, None): 0.0}
    heap = [(0.0, 0.0, s, None, ((s, None),))]
    found = None
    while heap:
        _, cost, c, d, trail = heapq.heappop(heap)
        if c == e:
            found = trail
            break
        if cost > best.get((c, d), float("inf")):
            continue
        for nd in dirs:
            n = (c[0] + nd[0], c[1] + nd[1])
            if not (0 <= n[0] <= GRID and 0 <= n[1] <= GRID) or (blocked(n) and n != e):
                continue
            nc = cost + 1 / GRID + (BEND if d is not None and nd != d else 0)
            h = (abs(n[0] - e[0]) + abs(n[1] - e[1])) / GRID
            if nc < best.get((n, nd), float("inf")):
                best[(n, nd)] = nc
                heapq.heappush(heap, (nc + h, nc, n, nd, trail + ((n, nd),)))
    if found is None:
        mx = (start[0] + end[0]) / 2
        return [start, (mx, start[1]), (mx, end[1]), end]
    corners = [found[i][0] for i in range(1, len(found) - 1) if found[i][1] != found[i + 1][1]]
    pts = [start] + [(c[0] / GRID, c[1] / GRID) for c in corners] + [end]
    if len(pts) >= 3:  # keep the first and last legs exactly orthogonal with the real endpoints
        a, b = pts[0], pts[1]
        pts[1] = (a[0], b[1]) if found[1][1][0] == 0 else (b[0], a[1])
        y, z = pts[-2], pts[-1]
        pts[-2] = (z[0], y[1]) if found[-1][1][0] == 0 else (y[0], z[1])
    return [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
