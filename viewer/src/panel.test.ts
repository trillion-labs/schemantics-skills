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

import { renderRevisionPanel, renderRight } from "./panel";

describe("saving with new errors (save guardrail)", () => {
  const err = (over = {}) => ({ rule: "interlock_broken", severity: "error" as const, sheet: "P-1", uid: "B", name: "P4711", message: "The trip <from> P4711 is gone", new: true, ...over });
  const accepted = { reason: "Moves <next> week", errors: [{ rule: "interlock_broken", message: "The trip is gone" }] };
  const plant = (revisions: any[] = [{ rev: "0", status: "issued-for-review", date: "2026-12-30" }]): any => ({ sheets: { S: { sheet: { drawing_number: "P-1", revisions }, items: [] } } });
  const change = [{ verb: "Removed", name: "trip", uid: "T" }];
  const draw = (refused?: any[]) => {
    const el = document.createElement("div");
    renderRight(el, plant(), "S", change, refused);
    return el;
  };

  it("asks for no reason until a save was refused", () => {
    const el = draw();
    expect(el.querySelector("#acceptReason")).toBeNull();
    expect(el.querySelector("#saveRev")!.textContent).toBe("Save as revision");
  });

  it("lists each new error with Locate and asks for a reason under the description", () => {
    const el = draw([err(), err({ uid: "C", name: "XV-9", sheet: "P-2", message: "Other sheet" })]);
    const box = el.querySelector("[data-testid=new-errors]")!;
    expect(box.querySelectorAll("li")).toHaveLength(2);
    expect(box.textContent).toContain("The trip <from> P4711 is gone"); // shown as text, never as markup
    expect(box.querySelector<HTMLElement>("[data-locate=C]")!.dataset.locateSheet).toBe("P-2");
    const ids = [...el.querySelectorAll("form#saveForm [id]")].map((e) => e.id);
    expect(ids).toEqual(["revDesc", "acceptReason", "saveRev"]);
    expect(el.querySelector("#saveRev")!.textContent).toBe("Save with this reason");
  });

  it("shows the accepted reason in the revisions table and in the revision itself", () => {
    const data = plant([{ rev: "1", status: "issued-for-review", date: "2026-12-30", accepted_errors: accepted }]);
    const el = document.createElement("div");
    renderRight(el, data, "S", []);
    expect(el.querySelector("tbody")!.textContent).toContain("Saved with 1 new error accepted: Moves <next> week");
    renderRevisionPanel(el, data, "S", { rev: "1", previous: "0", date: "2026-12-30" }, []);
    const card = el.querySelector("[data-testid=accepted-errors]")!;
    expect(card.textContent).toContain("Moves <next> week");
    expect(card.textContent).toContain("The trip is gone");
  });
});

describe("names of changed things", () => {
  it("uses the name the server gives, for a signal still on the drawing and for one that is gone", () => {
    const named: any = {
      sheets: { S: { items: [], lines: [], signals: [{ uid: "SIG" }] } },
      names: { SIG: "Signal PI-1 → HV-2", LOOP: "Loop L-1", GONE: "Signal HS-1 → HV-2" },
      diff: { added: { signals: [{ uid: "SIG" }] }, removed: { signals: [{ uid: "GONE" }] }, changed: [{ uid: "LOOP", type: "loop", fields: { members: [1, 2] } }] },
    };
    expect(changeLines(named).map((l) => l.name)).toEqual(["Signal PI-1 → HV-2", "Loop L-1", "Signal HS-1 → HV-2"]);
  });
});
