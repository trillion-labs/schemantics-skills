import { describe, expect, it } from "vitest";
import { changedUids, clusters, selectionFromClick } from "./drawing";

describe("clusters", () => {
  it("merges nearby boxes and keeps far ones apart", () => {
    const out = clusters([{ x0: 0, y0: 0, x1: 10, y1: 10 }, { x0: 15, y0: 0, x1: 20, y1: 10 }, { x0: 500, y0: 0, x1: 510, y1: 10 }], 5);
    expect(out).toHaveLength(2);
    expect(out[0]).toEqual({ x0: 0, y0: 0, x1: 20, y1: 10 });
  });
});

describe("selectionFromClick", () => {
  it("maps a click inside a data-uid group to its uid", () => {
    document.body.innerHTML = `<svg><g data-uid="01ABC"><polyline id="p"/></g><g class="static"><text id="t">x</text></g></svg>`;
    expect(selectionFromClick(document.getElementById("p"))).toBe("01ABC");
    expect(selectionFromClick(document.getElementById("t"))).toBeNull();
    expect(selectionFromClick(null)).toBeNull();
  });
});

describe("changedUids", () => {
  it("does not mark a whole pipe when its only change is an inserted item", () => {
    const s = changedUids({ added: { items: [{ uid: "V" }] }, changed: [{ uid: "L", type: "line", fields: { path: [["A"], ["A", "V"]] } }], removed: {} });
    expect([...s]).toEqual(["V"]);
  });

  it("collects added and changed objects but not the sheet itself", () => {
    const s = changedUids({ added: { items: [{ uid: "A" }], sheets: [{ uid: "S" }] }, changed: [{ uid: "B", type: "line", fields: { line_number: ["1", "2"] } }, { uid: "S2", type: "sheet", fields: {} }], removed: {} });
    expect([...s].sort()).toEqual(["A", "B"]);
  });
});

import { zoomToBox } from "./drawing";

describe("zoomToBox", () => {
  it("centres the box and zooms so it fills about a quarter of the view", () => {
    const v = zoomToBox({ x0: 100, y0: 50, x1: 120, y1: 60 }, 800, 600);
    const cx = 110 * v.k + v.x, cy = 55 * v.k + v.y;
    expect(cx).toBeCloseTo(400);
    expect(cy).toBeCloseTo(300);
    expect(20 * v.k).toBeLessThanOrEqual(800 / 2);
    expect(v.k).toBeGreaterThan(1);
  });
  it("never zooms past the maximum for tiny items", () => {
    expect(zoomToBox({ x0: 10, y0: 10, x1: 10.1, y1: 10.1 }, 800, 600).k).toBe(8);
  });
});

import { diffForSheet } from "./drawing";

describe("diffForSheet", () => {
  // Real-sheet benchmark: with unsaved changes on one sheet, another sheet showed them as its own "Rev 2 (unsaved)".
  const sheetA = { items: [{ uid: "A1" }, { uid: "V9" }], lines: [{ uid: "LA" }], signals: [{ uid: "SA" }] };
  const diff = {
    added: { items: [{ uid: "V9" }, { uid: "B7" }], signals: [{ uid: "SA" }] },
    changed: [{ uid: "LA", type: "line", fields: { path: [[], ["V9"]] } }, { uid: "LB", type: "line", fields: { path: [[], ["B7"]] } }],
    removed: { items: [{ uid: "OLD_A" }, { uid: "OLD_B" }] },
  };
  const removedSheet = { OLD_A: "sheetA", OLD_B: "sheetB" };

  it("keeps only what is on this sheet", () => {
    const d = diffForSheet(diff, sheetA, "sheetA", removedSheet);
    expect(d.added.items.map((o: any) => o.uid)).toEqual(["V9"]);
    expect(d.added.signals.map((o: any) => o.uid)).toEqual(["SA"]);
    expect(d.changed.map((c: any) => c.uid)).toEqual(["LA"]);
    expect(d.removed.items.map((o: any) => o.uid)).toEqual(["OLD_A"]);
  });

  it("a sheet with nothing changed gets an empty diff", () => {
    const d = diffForSheet(diff, { items: [{ uid: "Z" }] }, "sheetC", removedSheet);
    expect(Object.values(d.added).flat()).toEqual([]);
    expect(d.changed).toEqual([]);
    expect(Object.values(d.removed).flat()).toEqual([]);
  });
});
