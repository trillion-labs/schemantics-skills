// Drawing helpers: change marks, selection, pan/zoom. Pure functions are unit-tested.
export type Box = { x0: number; y0: number; x1: number; y1: number };

/** A box in sheet fractions (0-1, y down) -> drawing units. */
export function boxOf(b: number[], W: number, H: number): Box {
  return { x0: b[0] * W, y0: b[1] * H, x1: b[2] * W, y1: b[3] * H };
}

/** Group boxes that overlap once padded, so nearby changes share one revision mark. */
export function clusters(boxes: Box[], pad: number): Box[] {
  const out: Box[] = boxes.map((b) => ({ ...b }));
  let merged = true;
  while (merged) {
    merged = false;
    for (let i = 0; i < out.length && !merged; i++)
      for (let j = i + 1; j < out.length && !merged; j++) {
        const a = out[i], b = out[j];
        if (a.x0 - pad < b.x1 + pad && b.x0 - pad < a.x1 + pad && a.y0 - pad < b.y1 + pad && b.y0 - pad < a.y1 + pad) {
          out[i] = { x0: Math.min(a.x0, b.x0), y0: Math.min(a.y0, b.y0), x1: Math.max(a.x1, b.x1), y1: Math.max(a.y1, b.y1) };
          out.splice(j, 1);
          merged = true;
        }
      }
  }
  return out;
}

/** The uid of the drawn object a click landed on, or null for empty paper. */
export function selectionFromClick(target: Element | null): string | null {
  const g = target?.closest?.("[data-uid]");
  return g ? g.getAttribute("data-uid") : null;
}

type Diff = {
  added: Record<string, { uid: string }[]>;
  changed: { uid: string; type: string; fields?: Record<string, [unknown, unknown]> }[];
  removed: Record<string, { uid: string }[]>;
};

const SHEET_LISTS = ["items", "lines", "signals", "connectors", "boundaries", "loops"];

/** The part of a plant-wide diff that belongs to one sheet. Removed objects are no longer on any sheet, so the
 * server says which sheet each came from (`removedSheet`). */
export function diffForSheet(diff: any, sheet: any, sheetUid: string, removedSheet: Record<string, string> = {}): any {
  const here = new Set<string>();
  for (const k of SHEET_LISTS) for (const o of sheet?.[k] || []) here.add(o.uid);
  const keep = (lists: Record<string, any[]> | undefined, on: (uid: string) => boolean) =>
    Object.fromEntries(Object.entries(lists || {}).map(([k, list]) => [k, k === "sheets" ? [] : (list || []).filter((o) => on(o.uid))]));
  return {
    added: keep(diff?.added, (u) => here.has(u)),
    changed: (diff?.changed || []).filter((c: any) => c.type !== "sheet" && here.has(c.uid)),
    removed: keep(diff?.removed, (u) => removedSheet[u] === sheetUid),
  };
}

/** Objects to mark: everything added or changed since the last revision (sheet-level edits excluded). */
export function changedUids(diff: Diff | null | undefined): Set<string> {
  const out = new Set<string>();
  if (!diff) return out;
  for (const [k, list] of Object.entries(diff.added || {})) if (k !== "sheets") for (const o of list) out.add(o.uid);
  for (const c of diff.changed || []) {
    if (c.type === "sheet") continue;
    const keys = Object.keys(c.fields || {});
    if (c.type === "line" && keys.length === 1 && keys[0] === "path") {
      const [before, after] = (c.fields!.path as [string[], string[]]) || [[], []];
      const inserted = (after || []).filter((u) => !(before || []).includes(u));
      if (inserted.length && inserted.every((u) => out.has(u))) continue; // the new item carries the mark
    }
    out.add(c.uid);
  }
  return out;
}

/** Pan/zoom that centres `b` (drawing units) in a view of vw × vh px, the box taking about a quarter of it. */
export function zoomToBox(b: Box, vw: number, vh: number, maxK = 8): { x: number; y: number; k: number } {
  const w = Math.max(b.x1 - b.x0, 1e-6), h = Math.max(b.y1 - b.y0, 1e-6);
  const k = Math.min(maxK, (vw / 4) / w, (vh / 4) / h);
  const cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
  return { x: vw / 2 - cx * k, y: vh / 2 - cy * k, k };
}

/** Pan and zoom an inner element inside a wrapper with the mouse wheel and drag. */
export class PanZoom {
  x = 0; y = 0; k = 1;
  private drag: { x: number; y: number; moved: boolean } | null = null;
  /** While this says so, a drag on the drawing is not a pan (review mode draws boxes instead). */
  holdPan: () => boolean = () => false;
  constructor(private wrap: HTMLElement, private inner: HTMLElement, private size: () => { w: number; h: number }) {
    wrap.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = wrap.getBoundingClientRect();
      const f = Math.exp(-e.deltaY * 0.0015);
      const mx = e.clientX - r.left, my = e.clientY - r.top;
      this.x = mx - (mx - this.x) * f; this.y = my - (my - this.y) * f; this.k *= f;
      this.apply();
    }, { passive: false });
    wrap.addEventListener("pointerdown", (e) => { if (this.holdPan()) return; this.drag = { x: e.clientX, y: e.clientY, moved: false }; });
    window.addEventListener("pointermove", (e) => {
      if (!this.drag) return;
      const dx = e.clientX - this.drag.x, dy = e.clientY - this.drag.y;
      if (!this.drag.moved && Math.hypot(dx, dy) < 4) return;
      this.drag.moved = true; wrap.classList.add("drag");
      this.x += dx; this.y += dy; this.drag.x = e.clientX; this.drag.y = e.clientY;
      this.apply();
    });
    window.addEventListener("pointerup", () => { wrap.classList.remove("drag"); setTimeout(() => (this.drag = null)); });
  }
  get dragging() { return !!this.drag?.moved; }
  fit() {
    const r = this.wrap.getBoundingClientRect(), s = this.size();
    if (!s.w || !r.width) return;
    this.k = Math.min((r.width - 32) / s.w, (r.height - 32) / s.h);
    this.x = (r.width - s.w * this.k) / 2; this.y = (r.height - s.h * this.k) / 2;
    this.apply();
  }
  zoomTo(b: Box) {
    const r = this.wrap.getBoundingClientRect();
    Object.assign(this, zoomToBox(b, r.width, r.height));
    this.apply();
  }
  apply() { this.inner.style.transform = `translate(${this.x}px,${this.y}px) scale(${this.k})`; }
}
