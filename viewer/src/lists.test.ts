import { describe, expect, it } from "vitest";
import { buildLists, conditionOf } from "./lists";

const sheet: any = {
  sheet: { uid: "S", drawing_number: "PID-100" },
  items: [
    { uid: "T", kind: "equipment", class: "Tank", tag: "TK-100" },
    { uid: "P", kind: "equipment", class: "CentrifugalPump", tag: "P-101" },
    { uid: "V", kind: "piping_component", class: "BallValve", tag: "V-120", size: '4"', actuator: "pneumatic",
      fail_position: "closed", normal_position: "open" },
    { uid: "R", kind: "piping_component", class: "PipeReducer" },
    { uid: "LT", kind: "instrument", class: "ProcessInstrumentationFunction", tag: "LT-100", location: "field",
      measures: { item: "T" } },
    { uid: "LS", kind: "instrument", class: "ProcessInstrumentationFunction", tag: "LSHH-101", location: "field" },
  ],
  lines: [{ uid: "L", line_number: '4"-PW-001', size: '4"', service: "PW", spec: "A1", from: { item: "T" },
            to: { item: "P" }, path: ["V", "R"] }],
  signals: [{ uid: "G", from: "LS", to: "V", type: "electrical", purpose: "trip" },
            { uid: "H", from: "LT", to: "LS", type: "electrical", purpose: "measurement" }],
  loops: [{ uid: "LP", name: "L-100", kind: "control", members: [{ uid: "LT", role: "sensor" }] }],
  connectors: [], boundaries: [],
};

const diff = { added: { items: [{ uid: "V" }] }, changed: [{ uid: "L", type: "line", fields: { path: [[], []] } }],
               removed: { items: [{ uid: "OLD" }, { uid: "GONE" }] } };

describe("lists", () => {
  const l = buildLists([sheet], diff, [{ uid: "OLD", name: "XV-9", kind: "piping_component", class: "GateValve" },
                                       { uid: "GONE", name: "PI-7", kind: "instrument", class: "ProcessInstrumentationFunction" }]);
  it("line list: number, size, service, spec, from, to, in-line items, sheet", () => {
    expect(l.lines.rows[0]).toMatchObject({ uid: "L", delta: "~",
      cells: ['4"-PW-001', '4"', "PW", "A1", "TK-100", "P-101", "V-120, PipeReducer", "PID-100"] });
  });
  it("valve list: valves only, with operator, positions and line", () => {
    expect(l.valves.rows.map((r) => r.cells[0])).toEqual(["V-120", "XV-9"]);
    expect(l.valves.rows[0]).toMatchObject({ delta: "+",
      cells: ["V-120", "BallValve", '4"', "pneumatic", "closed", "open", '4"-PW-001', "PID-100"] });
    expect(l.valves.rows[1].delta).toBe("−");
  });
  it("instrument index: function, location, measures, loop", () => {
    expect(l.instruments.rows[0].cells).toEqual(["LT-100", "LT", "field", "TK-100", "L-100", "PID-100"]);
    expect(l.instruments.rows.at(-1)).toMatchObject({ delta: "−", cells: ["PI-7", "PI", "", "", "", ""] });
  });
  it("cause and effect: trip signals", () => {
    expect(l.ce.rows).toHaveLength(1);
    expect(l.ce.rows[0].cells).toEqual(["LSHH-101", "Level high-high", "V-120", "trip", ""]);
  });
  it("counts changed rows per list", () => {
    expect([l.lines.changed, l.valves.changed, l.instruments.changed, l.ce.changed]).toEqual([1, 2, 1, 0]);
  });
});

describe("conditionOf", () => {
  it("reads ISA letters", () => {
    expect(conditionOf("PSLL-4712")).toBe("Pressure low-low");
    expect(conditionOf("TSH 4750")).toBe("Temperature high");
    expect(conditionOf("HS-4750.01")).toBe("");
  });
});
