// Review of a drawing read from a scan: which items still need an engineer's confirmation, and how much of the
// drawing has been marked reviewed. Pure functions, unit-tested.

import { S } from "./strings";

export type Subsystem = { colour: string; label?: string };
export type ReviewItem = { uid: string; name: string; cls: string; confidence: number; confirmed: boolean; bbox: number[]; subsystem?: Subsystem };
export type Area = { uid: string; bbox: number[]; state: "reviewed" | "unreadable"; by?: string; note?: string };

/** Items Claude read from the drawing, lowest confidence first (then top to bottom, left to right). */
export function reviewItems(sheet: any): ReviewItem[] {
  return (sheet?.items || [])
    .filter((i: any) => i.provenance?.source === "claude-vision")
    .map((i: any) => ({
      uid: i.uid,
      name: i.tag || i.name || i.class,
      cls: i.class,
      confidence: i.provenance.confidence ?? 0,
      confirmed: i.provenance.review === "confirmed",
      bbox: i.position?.bbox || [0, 0, 0, 0],
      subsystem: i.subsystem,
    }))
    .sort((a: ReviewItem, b: ReviewItem) => a.confidence - b.confidence || a.bbox[1] - b.bbox[1] || a.bbox[0] - b.bbox[0]);
}

/** The subsystem marked on the drawing that an item sits in, in words ("" when none). */
export function subsystemText(s: Subsystem | undefined): string {
  if (!s) return "";
  return s.label ? S.subsystemNamed(s.label, s.colour) : S.subsystemColourOnly(s.colour);
}

/** The next unconfirmed item after `uid`, wrapping round; null when all are confirmed. */
export function nextToReview(list: ReviewItem[], uid: string | null): string | null {
  const at = list.findIndex((i) => i.uid === uid);
  for (let n = 1; n <= list.length; n++) {
    const i = list[(at + n + list.length) % list.length];
    if (!i.confirmed) return i.uid;
  }
  return null;
}

/** Area covered by boxes (sheet fractions), overlaps counted once. */
export function unionArea(boxes: number[][]): number {
  const xs = [...new Set(boxes.flatMap((b) => [b[0], b[2]]))].sort((a, b) => a - b);
  let total = 0;
  for (let i = 0; i + 1 < xs.length; i++) {
    const spans = boxes.filter((b) => b[0] <= xs[i] && b[2] >= xs[i + 1]).map((b) => [b[1], b[3]]).sort((a, b) => a[0] - b[0]);
    let covered = 0, top = -Infinity;
    for (const [y0, y1] of spans) {
      if (y0 > top) { covered += y1 - y0; top = y1; } else if (y1 > top) { covered += y1 - top; top = y1; }
    }
    total += (xs[i + 1] - xs[i]) * covered;
  }
  return total;
}

export function reviewProgress(sheet: any) {
  const list = reviewItems(sheet);
  const areas: Area[] = sheet?.review_areas || [];
  return {
    confirmed: list.filter((i) => i.confirmed).length,
    total: list.length,
    reviewedPct: Math.round(100 * unionArea(areas.filter((a) => a.state === "reviewed").map((a) => a.bbox))),
    unreadable: areas.filter((a) => a.state === "unreadable").length,
  };
}

/** A drag between two points in drawing units, as a box in sheet fractions; null for a click or a tiny drag. */
export function boxFromDrag(a: { x: number; y: number }, b: { x: number; y: number }, W: number, H: number): number[] | null {
  const clamp = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 1000) / 1000;
  const box = [clamp(Math.min(a.x, b.x) / W), clamp(Math.min(a.y, b.y) / H), clamp(Math.max(a.x, b.x) / W), clamp(Math.max(a.y, b.y) / H)];
  return box[2] - box[0] < 0.004 || box[3] - box[1] < 0.004 ? null : box;
}
