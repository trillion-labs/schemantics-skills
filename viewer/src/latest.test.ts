import { describe, expect, it } from "vitest";
import { latestOnly } from "./latest";

const later = <T>(ms: number, v: T) => new Promise<T>((ok) => setTimeout(() => ok(v), ms));

describe("latestOnly", () => {
  it("drops an answer that arrives after a newer request was made", async () => {
    const applied: string[] = [];
    const run = latestOnly();
    const slow = run(() => later(30, "Rev 1"), (v) => applied.push(v));
    const fast = run(() => later(5, "Rev 0"), (v) => applied.push(v));
    await Promise.all([slow, fast]);
    expect(applied).toEqual(["Rev 0"]);
  });
  it("applies answers that are still the latest", async () => {
    const applied: string[] = [];
    const run = latestOnly();
    await run(() => later(1, "a"), (v) => applied.push(v));
    await run(() => later(1, "b"), (v) => applied.push(v));
    expect(applied).toEqual(["a", "b"]);
  });
});
