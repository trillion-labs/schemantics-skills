// Play mode: a connectivity walkthrough of one drawing. Not a process simulation: flow means "connected to a
// source through open valves", following each pipe from its start to its end as drawn.

export type ValveState = { open: boolean; why: string }; // why: drawing | assumed | you | trip <TAG>
export type Scenario = { valves?: Record<string, boolean>; trips?: string[] }; // keyed by tag (or uid)
export type Endpoint = { uid: string; name: string; live: boolean };
export type PlayResult = {
  valves: Map<string, ValveState>;
  lineFlow: Map<string, "full" | "partial" | "none">;
  lineNames: Map<string, string>;
  live: Set<string>;
  flowingSegments: Map<string, boolean[]>; // per line, one entry per segment between consecutive nodes
  endpoints: Endpoint[]; // sinks and equipment, with whether flow reaches them
  noFlow: Endpoint[];
  tripsAvailable: { uid: string; tag: string }[];
};

const STORAGE = /Tank|Vessel|Silo|Drum|Column|Container|Bin/;
const isValve = (i: any) => i?.kind === "piping_component" && /Valve$/.test(i.class || "");

export function runPlay(sheet: any, scenario: Scenario): PlayResult {
  const items: Map<string, any> = new Map((sheet.items || []).map((i: any) => [i.uid, i]));
  const byTag = new Map<string, string>();
  for (const i of sheet.items || []) if (i.tag) byTag.set(norm(i.tag), i.uid);
  const resolve = (k: string) => (items.has(k) ? k : byTag.get(norm(k)));

  // valve positions: drawing (or assumed open), then your choices, then trips
  const valves = new Map<string, ValveState>();
  for (const i of sheet.items || []) {
    if (!isValve(i)) continue;
    valves.set(i.uid, i.normal_position ? { open: i.normal_position === "open", why: "drawing" } : { open: true, why: "assumed" });
  }
  for (const [k, open] of Object.entries(scenario.valves || {})) {
    const uid = resolve(k);
    if (uid && valves.has(uid)) valves.set(uid, { open, why: "you" });
  }
  const trips = (sheet.signals || []).filter((s: any) => s.purpose === "trip");
  const tripTargets = new Set(trips.map((s: any) => s.to));
  const initiators = [...new Set(trips.map((s: any) => s.from))].filter((u) => !tripTargets.has(u)) as string[];
  for (const t of scenario.trips || []) {
    const start = resolve(t);
    if (!start) continue;
    const seen = new Set([start]);
    const queue = [start];
    while (queue.length) {
      const u = queue.shift()!;
      for (const s of trips.filter((x: any) => x.from === u)) {
        if (seen.has(s.to)) continue;
        seen.add(s.to);
        const target = items.get(s.to);
        if (isValve(target)) {
          const fail = target.fail_position;
          if (fail !== "FL" && fail !== "FI") valves.set(target.uid, { open: fail === "FO", why: `trip ${items.get(start)?.tag || t}` });
        } else queue.push(s.to);
      }
    }
  }

  // the pipe network: one edge per segment between consecutive nodes on a line
  const lineById: Map<string, any> = new Map((sheet.lines || []).map((l: any) => [l.uid, l]));
  const endNode = (ref: any): string | null => {
    if (!ref) return null;
    if (ref.line) {
      const l = lineById.get(ref.line);
      return ref.after || (l && (l.path?.[0] || endNode(l.from))) || null;
    }
    return ref.item || ref.connector || ref.boundary || null;
  };
  const chains = new Map<string, string[]>();
  const out = new Map<string, { to: string; line: string; seg: number }[]>();
  for (const l of sheet.lines || []) {
    const chain = [endNode(l.from), ...(l.path || []), endNode(l.to)].filter((x): x is string => !!x);
    chains.set(l.uid, chain);
    chain.slice(0, -1).forEach((a, k) => {
      if (!out.has(a)) out.set(a, []);
      out.get(a)!.push({ to: chain[k + 1], line: l.uid, seg: k });
    });
  }
  const passable = (u: string) => !valves.has(u) || valves.get(u)!.open;

  // sources: feed boundaries, incoming off-page connectors, and storage that holds inventory
  const sources = new Set<string>([
    ...(sheet.boundaries || []).filter((b: any) => b.direction === "source").map((b: any) => b.uid),
    ...(sheet.connectors || []).filter((c: any) => c.direction === "in").map((c: any) => c.uid),
    ...(sheet.items || []).filter((i: any) => i.kind === "equipment" && STORAGE.test(i.class || "")).map((i: any) => i.uid),
  ]);
  const live = new Set<string>(sources);
  const queue = [...sources];
  while (queue.length) {
    const u = queue.shift()!;
    if (!passable(u)) continue;
    for (const e of out.get(u) || []) {
      if (!live.has(e.to)) {
        live.add(e.to);
        queue.push(e.to);
      }
    }
  }

  const lineFlow = new Map<string, "full" | "partial" | "none">();
  const flowingSegments = new Map<string, boolean[]>();
  const lineNames = new Map<string, string>();
  for (const [uid, chain] of chains) {
    const segs = chain.slice(0, -1).map((a) => live.has(a) && passable(a));
    flowingSegments.set(uid, segs);
    lineFlow.set(uid, segs.length && segs.every(Boolean) ? "full" : segs.some(Boolean) ? "partial" : "none");
    lineNames.set(uid, lineById.get(uid).line_number || uid);
  }

  const endpoints: Endpoint[] = [
    ...(sheet.boundaries || []).filter((b: any) => b.direction === "sink").map((b: any) => ({ uid: b.uid, name: b.name })),
    ...(sheet.connectors || []).filter((c: any) => c.direction === "out").map((c: any) => ({ uid: c.uid, name: c.name || c.line_number || "off-page" })),
    ...(sheet.items || []).filter((i: any) => i.kind === "equipment").map((i: any) => ({ uid: i.uid, name: i.tag || i.class })),
  ].map((e) => ({ ...e, live: live.has(e.uid) }));

  return {
    valves, lineFlow, lineNames, live, flowingSegments, endpoints,
    noFlow: endpoints.filter((e) => !e.live),
    tripsAvailable: initiators.map((u) => ({ uid: u, tag: items.get(u)?.tag || u })),
  };
}

/** What behaves differently when the same scenario runs on two revisions. */
export function compareRuns(before: PlayResult, after: PlayResult): { name: string; before: string; after: string }[] {
  const out: { name: string; before: string; after: string }[] = [];
  const lines = (r: PlayResult) => new Map([...r.lineFlow].map(([uid, f]) => [r.lineNames.get(uid)!, f]));
  const a = lines(before), b = lines(after);
  for (const name of new Set([...a.keys(), ...b.keys()])) {
    const x = a.get(name) || "not drawn", y = b.get(name) || "not drawn";
    if (x !== y) out.push({ name, before: x, after: y });
  }
  const ends = (r: PlayResult) => new Map(r.endpoints.map((e) => [e.name, e.live ? "flow" : "no flow"]));
  const c = ends(before), d = ends(after);
  for (const name of new Set([...c.keys(), ...d.keys()])) {
    const x = c.get(name) || "not drawn", y = d.get(name) || "not drawn";
    if (x !== y) out.push({ name, before: x, after: y });
  }
  return out;
}

function norm(tag: string): string {
  return tag.toUpperCase().replace(/[\s_\-./]+/g, "");
}
