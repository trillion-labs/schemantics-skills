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
