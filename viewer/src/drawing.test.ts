import { describe, expect, it } from "vitest";
import { changedUids, cloudPath, clusters, selectionFromClick } from "./drawing";

function pathPoints(d: string): [number, number][] {
  return [...d.matchAll(/(?:M|\s)(-?[\d.]+),(-?[\d.]+)/g)].map((m) => [+m[1], +m[2]]);
}

describe("cloudPath", () => {
  it("is a closed path enclosing the padded box", () => {
    const d = cloudPath({ x0: 100, y0: 50, x1: 160, y1: 80 }, 10);
    expect(d.startsWith("M")).toBe(true);
    expect(d.trim().endsWith("Z")).toBe(true);
    const pts = pathPoints(d);
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    expect(Math.min(...xs)).toBeLessThanOrEqual(90);
    expect(Math.max(...xs)).toBeGreaterThanOrEqual(170);
    expect(Math.min(...ys)).toBeLessThanOrEqual(40);
    expect(Math.max(...ys)).toBeGreaterThanOrEqual(90);
    expect(d).toContain(" A");
  });
});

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
  it("does not cloud a whole pipe when its only change is an inserted item", () => {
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
