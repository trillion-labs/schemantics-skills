import { describe, expect, it } from "vitest";
import { compareRuns, runPlay } from "./play";

// boundary IN → V1 → TK (tank) → P (pump) → V2 → boundary OUT; LSHH trips V1 via relay
const sheet = (over: any = {}): any => ({
  sheet: { uid: "S", drawing_number: "PID-1" },
  items: [
    { uid: "V1", kind: "piping_component", class: "BallValve", tag: "V-1", fail_position: "FC" },
    { uid: "TK", kind: "equipment", class: "Tank", tag: "TK-1" },
    { uid: "P", kind: "equipment", class: "CentrifugalPump", tag: "P-1" },
    { uid: "V2", kind: "piping_component", class: "GateValve", tag: "V-2", ...(over.v2 || {}) },
    { uid: "LS", kind: "instrument", class: "ProcessInstrumentationFunction", tag: "LSHH-1" },
    { uid: "RY", kind: "instrument", class: "ProcessInstrumentationFunction", tag: "UY-1" },
  ],
  lines: [
    { uid: "L1", line_number: "L-1", from: { boundary: "IN" }, to: { item: "TK" }, path: ["V1"], flow_direction: "shown" },
    { uid: "L2", line_number: "L-2", from: { item: "TK" }, to: { item: "P" }, path: [], flow_direction: "shown" },
    { uid: "L3", line_number: "L-3", from: { item: "P" }, to: { boundary: "OUT" }, path: ["V2"], flow_direction: "shown" },
  ],
  signals: [
    { uid: "G1", from: "LS", to: "RY", purpose: "trip" },
    { uid: "G2", from: "RY", to: "V1", purpose: "trip" },
  ],
  connectors: [],
  boundaries: [{ uid: "IN", name: "feed", direction: "source" }, { uid: "OUT", name: "product", direction: "sink" }],
  loops: [],
});

describe("Play mode flow", () => {
  it("flows from sources through open valves, with assumed positions marked", () => {
    const r = runPlay(sheet(), {});
    expect(r.lineFlow.get("L1")).toBe("full");
    expect(r.lineFlow.get("L3")).toBe("full");
    expect(r.valves.get("V2")).toEqual({ open: true, why: "assumed" });
    expect(r.noFlow).toEqual([]);
  });

  it("a closed valve stops flow downstream; the tank still feeds the rest", () => {
    const r = runPlay(sheet(), { valves: { "V-1": false } });
    expect(r.valves.get("V1")).toEqual({ open: false, why: "you" });
    expect(r.lineFlow.get("L1")).toBe("partial");
    expect(r.lineFlow.get("L3")).toBe("full"); // the tank holds inventory: it is a source too
  });

  it("closing the outlet starves the line after it", () => {
    const r = runPlay(sheet(), { valves: { "V-2": false } });
    expect(r.lineFlow.get("L3")).toBe("partial");
    expect(r.noFlow.map((n) => n.name)).toEqual(["product"]);
  });

  it("uses the drawing's normal position", () => {
    const r = runPlay(sheet({ v2: { normal_position: "closed" } }), {});
    expect(r.valves.get("V2")).toEqual({ open: false, why: "drawing" });
  });

  it("a trip follows signals through relays to the valve's fail position", () => {
    const r = runPlay(sheet(), { trips: ["LSHH-1"] });
    expect(r.valves.get("V1")).toEqual({ open: false, why: "trip LSHH-1" });
    expect(r.tripsAvailable.map((t) => t.tag)).toEqual(["LSHH-1"]);
  });

  it("compares the same scenario on two revisions", () => {
    const before = sheet();
    const after = sheet({ v2: { normal_position: "closed" } });
    const diff = compareRuns(runPlay(before, {}), runPlay(after, {}));
    expect(diff).toContainEqual({ name: "L-3", before: "full", after: "partial" });
    expect(diff).toContainEqual({ name: "product", before: "flow", after: "no flow" });
  });
});
