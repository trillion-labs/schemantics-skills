import { describe, expect, it } from "vitest";
import { chatReduce, initialChat } from "./chat";
import { BANNED, S } from "./strings";

describe("chat state", () => {
  it("goes idle → working on send → idle on done", () => {
    const w = chatReduce(initialChat, { type: "send" });
    expect(w.status).toBe("working");
    const p = chatReduce(w, { type: "progress", text: "schemantics change insert-in-line" });
    expect(p.progress).toEqual(["schemantics change insert-in-line"]);
    expect(chatReduce(p, { type: "done", text: "Added V-120" })).toEqual({ status: "idle", message: "Added V-120", progress: [] });
  });
  it("shows the error message on error", () => {
    const e = chatReduce(chatReduce(initialChat, { type: "send" }), { type: "error", message: "Claude Code was not found." });
    expect(e.status).toBe("error");
    expect(e.message).toBe("Claude Code was not found.");
  });
  it("is busy on a 409", () => {
    expect(chatReduce(initialChat, { type: "conflict", message: S.busy }).status).toBe("busy");
  });
});

describe("strings", () => {
  it("contain no banned words", () => {
    const texts = (v: unknown): string[] =>
      typeof v === "function" ? [String((v as (...a: unknown[]) => unknown)("1", "1"))]
        : v && typeof v === "object" ? Object.values(v).flatMap(texts) : [String(v)];
    const all = Object.values(S).flatMap(texts);
    expect(all.length).toBeGreaterThan(50);
    for (const s of all) expect(s, s).not.toMatch(BANNED);
  });
});
