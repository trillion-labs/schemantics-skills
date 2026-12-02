import { describe, expect, it } from "vitest";
import { buildScene, SHEET_W } from "./scene";

const sheet: any = {
  sheet: { uid: "S" },
  items: [
    { uid: "T", kind: "equipment", class: "Tank", tag: "TK-100", position: { bbox: [0.1, 0.3, 0.25, 0.6] } },
    { uid: "P", kind: "equipment", class: "CentrifugalPump", tag: "P-101", position: { bbox: [0.4, 0.5, 0.45, 0.55] } },
    { uid: "H", kind: "equipment", class: "PlateHeatExchanger", tag: "H-1", position: { bbox: [0.6, 0.5, 0.7, 0.6] } },
    { uid: "V", kind: "piping_component", class: "BallValve", tag: "V-120", position: { bbox: [0.3, 0.58, 0.32, 0.6] } },
    { uid: "R", kind: "piping_component", class: "PipeReducer", position: { bbox: [0.35, 0.58, 0.36, 0.6] } },
    { uid: "F", kind: "instrument", class: "ProcessInstrumentationFunction", location: "field", tag: "LT 1", position: { bbox: [0.2, 0.2, 0.22, 0.22] } },
    { uid: "C", kind: "instrument", class: "ProcessInstrumentationFunction", location: "control-room", tag: "LIC 1", position: { bbox: [0.3, 0.2, 0.32, 0.22] } },
  ],
  lines: [{ uid: "L", from: { item: "T" }, to: { item: "P" }, path: ["V"] }],
  signals: [{ uid: "G", from: "F", to: "C" }],
  connectors: [],
  boundaries: [],
};

const byUid = (nodes: any[], uid: string) => nodes.find((n) => n.uid === uid);

describe("Plant 3D shapes (spec §4 table)", () => {
  const nodes = buildScene(sheet, { mode: "plant", aspect: 0.5 });
  it("picks one primitive per kind", () => {
    expect(byUid(nodes, "T").shape).toBe("vessel");
    expect(byUid(nodes, "P").shape).toBe("pump");
    expect(byUid(nodes, "H").shape).toBe("box");
    expect(byUid(nodes, "V").shape).toBe("valve");
    expect(byUid(nodes, "R").shape).toBe("sphere");
    expect(byUid(nodes, "F").shape).toBe("instrument-field");
    expect(byUid(nodes, "C").shape).toBe("instrument-room");
  });
  it("places items at their drawing position on a 120-unit sheet", () => {
    const t = byUid(nodes, "T");
    expect(t.x).toBeCloseTo((0.175 - 0.5) * SHEET_W);
    expect(t.z).toBeCloseTo((0.45 - 0.5) * SHEET_W * 0.5);
  });
  it("runs pipes as right-angled tubes at height 4 through their items", () => {
    const l = byUid(nodes, "L");
    expect(l.shape).toBe("tube");
    expect(l.radius).toBe(0.3);
    expect(l.points.every((p: number[]) => p[1] === 4)).toBe(true);
    for (let i = 1; i < l.points.length; i++) {
      const [a, b] = [l.points[i - 1], l.points[i]];
      expect(a[0] === b[0] || a[2] === b[2]).toBe(true);
    }
    expect(l.points.length).toBeGreaterThanOrEqual(3);
  });
});

describe("Topology markers", () => {
  const nodes = buildScene(sheet, { mode: "topology", aspect: 0.5 });
  it("uses cube, octahedron and sphere at the spec heights", () => {
    expect(byUid(nodes, "T")).toMatchObject({ shape: "cube", y: 2.4 });
    expect(byUid(nodes, "V")).toMatchObject({ shape: "octahedron", y: 1.4 });
    expect(byUid(nodes, "F")).toMatchObject({ shape: "sphere", y: 4 });
    expect(byUid(nodes, "L")).toMatchObject({ shape: "tube", radius: 0.22 });
    expect(byUid(nodes, "G").shape).toBe("dashed");
  });
});

describe("change state", () => {
  it("marks changed items and adds faint removed ones", () => {
    const nodes = buildScene(sheet, {
      mode: "plant", aspect: 0.5, changed: new Set(["V"]),
      removed: [{ uid: "X", name: "XV-9", bbox: [0.5, 0.5, 0.52, 0.52] }],
    });
    expect(byUid(nodes, "V").state).toBe("changed");
    expect(byUid(nodes, "P").state).toBe("normal");
    expect(byUid(nodes, "X")).toMatchObject({ state: "removed", label: "XV-9" });
  });
});
