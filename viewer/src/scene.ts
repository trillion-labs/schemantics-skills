// What to draw in Topology and Plant 3D (spec §4), as plain data: tested without a GPU, drawn by view3d.ts.
// Scene units: the sheet is 120 wide, depth by its aspect ratio; x right, y up, z down the sheet.

export const SHEET_W = 120;

export type State = "normal" | "changed" | "removed";
export type Node = {
  uid: string;
  shape: string;
  x: number;
  y: number;
  z: number;
  w?: number;
  d?: number;
  r?: number;
  radius?: number;
  points?: number[][];
  state: State;
  label?: string;
};

type Removed = { uid: string; name: string; bbox: number[] };
type Options = { mode: "topology" | "plant"; aspect: number; changed?: Set<string>; removed?: Removed[] };

function plantShape(item: any): string {
  const cls: string = item.class || "";
  if (item.kind === "equipment") {
    if (/Silo|Tank|Vessel|Drum|Column/.test(cls)) return "vessel";
    if (/Conveyor/.test(cls)) return "conveyor";
    if (/Pump|Compressor|Blower|Fan/.test(cls)) return "pump";
    if (/Motor|Drive/.test(cls)) return "motor";
    return "box";
  }
  if (item.kind === "piping_component") return /Valve$/.test(cls) ? "valve" : "sphere";
  if (cls === "InlineMeasuringElement") return "sphere";
  return ["control-room", "dcs", "plc", "sis"].includes(item.location) ? "instrument-room" : "instrument-field";
}

function topologyShape(item: any): [string, number] {
  if (item.kind === "equipment") return ["cube", 2.4];
  if (item.kind === "piping_component" || item.class === "InlineMeasuringElement") return ["octahedron", 1.4];
  return ["sphere", 4];
}

export function buildScene(sheet: any, opt: Options): Node[] {
  const W = SHEET_W;
  const H = SHEET_W * opt.aspect;
  const changed = opt.changed || new Set<string>();
  const X = (fx: number) => (fx - 0.5) * W;
  const Z = (fy: number) => (fy - 0.5) * H;
  const centre = (b: number[]) => [X((b[0] + b[2]) / 2), Z((b[1] + b[3]) / 2)];
  const items: Record<string, any> = Object.fromEntries((sheet.items || []).map((i: any) => [i.uid, i]));
  const placed: Record<string, number[]> = {};
  for (const k of ["connectors", "boundaries"]) {
    for (const o of sheet[k] || []) if (o.position?.bbox) placed[o.uid] = centre(o.position.bbox);
  }
  for (const i of sheet.items || []) placed[i.uid] = centre(i.position.bbox);
  const state = (uid: string): State => (changed.has(uid) ? "changed" : "normal");
  const out: Node[] = [];

  for (const it of sheet.items || []) {
    const b = it.position.bbox;
    const [x, z] = placed[it.uid];
    const w = (b[2] - b[0]) * W;
    const d = (b[3] - b[1]) * H;
    const base = { uid: it.uid, x, z, w, d, state: state(it.uid), label: it.tag || undefined };
    if (opt.mode === "topology") {
      const [shape, y] = topologyShape(it);
      out.push({ ...base, shape, y });
      continue;
    }
    const shape = plantShape(it);
    const node: Node = { ...base, shape, y: 0 };
    if (shape === "vessel") node.r = 0.45 * Math.min(w, d);
    if (shape === "valve" || shape === "sphere") node.y = 4;
    out.push(node);
  }

  const pipeY = opt.mode === "plant" ? 4 : 1.2;
  const endPoint = (ref: any): number[] | null => {
    if (!ref) return null;
    const uid = ref.item || ref.connector || ref.boundary || ref.after;
    return uid && placed[uid] ? placed[uid] : null;
  };
  for (const ln of sheet.lines || []) {
    let flat: number[][];
    if (ln.route?.length >= 2) flat = ln.route.map((p: number[]) => [X(p[0]), Z(p[1])]);
    else {
      flat = [endPoint(ln.from), ...(ln.path || []).map((u: string) => placed[u] || null), endPoint(ln.to)].filter(
        (p): p is number[] => p !== null,
      );
    }
    if (flat.length < 2) continue;
    const pts: number[][] = [[flat[0][0], pipeY, flat[0][1]]];
    for (let i = 1; i < flat.length; i++) {
      const prev = pts[pts.length - 1];
      const [bx, bz] = flat[i];
      if (prev[0] !== bx && prev[2] !== bz) pts.push([bx, pipeY, prev[2]]); // right-angled corner
      if (prev[0] !== bx || prev[2] !== bz) pts.push([bx, pipeY, bz]);
    }
    if (pts.length < 2) continue;
    out.push({ uid: ln.uid, shape: "tube", x: 0, y: pipeY, z: 0, radius: opt.mode === "plant" ? 0.3 : 0.22,
               points: pts, state: state(ln.uid), label: ln.line_number || undefined });
  }

  if (opt.mode === "topology") {
    for (const s of sheet.signals || []) {
      const a = placed[s.from];
      const b = placed[s.to];
      if (!a || !b) continue;
      out.push({ uid: s.uid, shape: "dashed", x: 0, y: 4, z: 0, points: [[a[0], 4, a[1]], [b[0], 4, b[1]]],
                 state: state(s.uid) });
    }
  }

  for (const r of opt.removed || []) {
    const [x, z] = centre(r.bbox);
    out.push({ uid: r.uid, shape: "ghost", x, y: 1.2, z, w: (r.bbox[2] - r.bbox[0]) * W,
               d: (r.bbox[3] - r.bbox[1]) * H, state: "removed", label: r.name });
  }
  return out;
}
