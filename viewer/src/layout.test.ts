import { describe, expect, it } from "vitest";
import { gridColumns, panelDefaults } from "./layout";

describe("side panels", () => {
  it("start open on wide screens and closed on narrow ones", () => {
    expect(panelDefaults(1440)).toEqual({ left: true, right: true });
    expect(panelDefaults(800)).toEqual({ left: false, right: true });
    expect(panelDefaults(600)).toEqual({ left: false, right: false });
  });
  it("give the drawing the space of a hidden panel", () => {
    expect(gridColumns({ left: true, right: true }, 1440)).toBe("236px minmax(0,1fr) 320px");
    expect(gridColumns({ left: false, right: true }, 1440)).toBe("0 minmax(0,1fr) 320px");
    expect(gridColumns({ left: false, right: false }, 1440)).toBe("0 minmax(0,1fr) 0");
    expect(gridColumns({ left: true, right: true }, 1000)).toBe("200px minmax(0,1fr) 270px");
  });
});

import { asDrawers } from "./layout";

describe("narrow screens", () => {
  it("open panels slide over the drawing instead of squeezing it", () => {
    expect(asDrawers(297)).toBe(true);
    expect(asDrawers(1024)).toBe(false);
    expect(gridColumns({ left: true, right: true }, 297)).toBe("0 minmax(0,1fr) 0");
  });
});
