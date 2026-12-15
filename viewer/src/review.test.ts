import { describe, expect, it } from "vitest";
import { boxFromDrag, nextToReview, reviewItems, reviewProgress, subsystemText, unionArea } from "./review";
import { itemMenu } from "./reviewPanel";

const item = (uid: string, conf: number | undefined, extra: any = {}) => ({
  uid, kind: "instrument", class: "ProcessInstrumentationFunction", tag: uid.toUpperCase(),
  position: { bbox: [0.1, 0.1, 0.2, 0.2] },
  provenance: conf === undefined ? { source: "manual" } : { source: "claude-vision", confidence: conf, ...extra },
});

describe("reviewItems", () => {
  it("lists only items read from the drawing, lowest confidence first", () => {
    const sheet = { items: [item("a", 0.9), item("b", undefined), item("c", 0.6), item("d", 0.8)] };
    expect(reviewItems(sheet).map((i) => i.uid)).toEqual(["c", "d", "a"]);
  });
  it("marks confirmed items", () => {
    const sheet = { items: [item("a", 0.9, { review: "confirmed" }), item("c", 0.6)] };
    expect(reviewItems(sheet).map((i) => [i.uid, i.confirmed])).toEqual([["c", false], ["a", true]]);
  });
  it("an empty sheet has nothing to review", () => expect(reviewItems({})).toEqual([]));
  it("carries the marked subsystem an item sits in", () => {
    const a = { ...item("a", 0.9), subsystem: { label: "SS-01 Feed", colour: "green" } };
    expect(reviewItems({ items: [a, item("b", 0.8)] }).map((i) => i.subsystem)).toEqual([undefined, { label: "SS-01 Feed", colour: "green" }]);
  });
});

describe("subsystem on the item card", () => {
  it("names the subsystem, or its colour when no label was read", () => {
    expect(subsystemText({ label: "SS-01 Feed", colour: "green" })).toBe("Subsystem SS-01 Feed (green)");
    expect(subsystemText({ colour: "pink" })).toBe("In the pink marked area");
    expect(subsystemText(undefined)).toBe("");
  });
  it("shows it when an item is clicked", () => {
    const [i] = reviewItems({ items: [{ ...item("a", 0.9), subsystem: { label: "SS-01 Feed", colour: "green" } }] });
    expect(itemMenu(i)).toContain("Subsystem SS-01 Feed (green)");
  });
});

describe("nextToReview", () => {
  const list = reviewItems({ items: [item("a", 0.5), item("b", 0.6, { review: "confirmed" }), item("c", 0.7)] });
  it("skips confirmed items", () => expect(nextToReview(list, "a")).toBe("c"));
  it("wraps to the first open item", () => expect(nextToReview(list, "c")).toBe("a"));
  it("is null when everything is confirmed", () =>
    expect(nextToReview(reviewItems({ items: [item("a", 0.5, { review: "confirmed" })] }), "a")).toBeNull());
});

describe("unionArea", () => {
  it("counts overlapping boxes once", () => {
    expect(unionArea([[0, 0, 0.5, 0.5], [0.25, 0, 0.75, 0.5]])).toBeCloseTo(0.375);
  });
  it("is 0 with no boxes", () => expect(unionArea([])).toBe(0));
});

describe("reviewProgress", () => {
  it("counts confirmed items, the reviewed share and unreadable areas", () => {
    const sheet = {
      items: [item("a", 0.5, { review: "confirmed" }), item("b", 0.6)],
      review_areas: [
        { uid: "r1", bbox: [0, 0, 0.5, 0.5], state: "reviewed" },
        { uid: "r2", bbox: [0.25, 0, 0.75, 0.5], state: "reviewed" },
        { uid: "r3", bbox: [0.8, 0.8, 0.9, 0.9], state: "unreadable" },
      ],
    };
    expect(reviewProgress(sheet)).toEqual({ confirmed: 1, total: 2, reviewedPct: 38, unreadable: 1 });
  });
});

describe("boxFromDrag", () => {
  it("turns two drawing points into a sheet box, any drag direction, rounded", () => {
    expect(boxFromDrag({ x: 300, y: 70 }, { x: 100, y: 10 }, 1000, 500)).toEqual([0.1, 0.02, 0.3, 0.14]);
  });
  it("keeps the box on the sheet", () => {
    expect(boxFromDrag({ x: -50, y: -5 }, { x: 1200, y: 600 }, 1000, 500)).toEqual([0, 0, 1, 1]);
  });
  it("ignores a click or a tiny drag", () => {
    expect(boxFromDrag({ x: 100, y: 100 }, { x: 102, y: 101 }, 1000, 500)).toBeNull();
  });
});
