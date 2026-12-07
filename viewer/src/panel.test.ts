import { describe, expect, it } from "vitest";
import { boxOf } from "./drawing";
import { changeLines } from "./panel";

const data: any = {
  sheets: { S: { items: [{ uid: "A", tag: "V-120" }, { uid: "B", tag: "P4711" }], lines: [] } },
  diff: { added: {}, removed: {}, changed: [] },
};

describe("changeLines for a revision", () => {
  it("uses the revision's own changes and names removed items", () => {
    const diff = { added: { items: [{ uid: "A" }] }, removed: { items: [{ uid: "Z" }] }, changed: [{ uid: "B", type: "item", fields: { tag: [1, 2] } }] };
    const lines = changeLines(data, diff, { Z: "XV-9" });
    expect(lines.map((l) => `${l.verb} ${l.name}`)).toEqual(["Added V-120", "Updated P4711", "Removed XV-9"]);
  });
});

describe("boxOf", () => {
  it("turns a sheet-fraction box into drawing units", () => {
    expect(boxOf([0.1, 0.2, 0.3, 0.4], 1000, 500)).toEqual({ x0: 100, y0: 100, x1: 300, y1: 200 });
  });
});

describe("change lines carry the object to locate", () => {
  it("keeps the uid of each changed object", () => {
    const lines = changeLines(data, { added: { items: [{ uid: "A" }] }, removed: {}, changed: [] });
    expect(lines[0].uid).toBe("A");
  });
});

import { asBuiltRev, nextSteps, whoLine } from "./panel";

describe("revision lifecycle (R7)", () => {
  it("offers the next steps forward only", () => {
    expect(nextSteps("issued-for-review")).toEqual(["approved", "issued-for-construction", "as-built"]);
    expect(nextSteps("approved")).toEqual(["issued-for-construction", "as-built"]);
    expect(nextSteps("as-built")).toEqual([]);
    expect(nextSteps("superseded")).toEqual([]);
  });

  it("says who approved, installed and verified", () => {
    const r = { approvals: [{ by: "J. Kim", date: "2026-12-08" }], installed_by: "Crew B", verified_by: "S. Park", installed_date: "2026-12-20" };
    expect(whoLine(r)).toBe("approved by J. Kim · installed 2026-12-20 by Crew B · verified by S. Park");
    expect(whoLine({})).toBe("");
  });

  it("finds the as-built revision", () => {
    expect(asBuiltRev([{ rev: "0", status: "superseded" }, { rev: "1", status: "as-built" }, { rev: "2", status: "issued-for-review" }])).toBe("1");
    expect(asBuiltRev([{ rev: "0", status: "issued-for-review" }])).toBeNull();
  });
});
