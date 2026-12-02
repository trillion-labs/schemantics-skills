// The four engineering lists (spec §5): line list, instrument index, valve list, cause and effect.
// Built from the plant files; Δ marks what the change being viewed touched: + added, ~ changed, − removed.

export type Row = { uid: string; delta: "" | "+" | "~" | "−"; cells: string[]; sheet?: string };
export type List = { columns: string[]; rows: Row[]; changed: number };
export type Lists = { lines: List; instruments: List; valves: List; ce: List };

const VARIABLE: Record<string, string> = {
  A: "Analysis", F: "Flow", L: "Level", P: "Pressure", T: "Temperature", W: "Weight", S: "Speed", V: "Vibration",
  Z: "Position", D: "Density", E: "Voltage", J: "Power", Q: "Quantity",
};

/** "LSHH-101" -> "Level high-high": the measured variable and the switch setting, from ISA letters. */
export function conditionOf(tag: string | undefined): string {
  const letters = /^([A-Z]+)/.exec((tag || "").toUpperCase())?.[1] || "";
  const variable = VARIABLE[letters[0]];
  const m = /(HH|LL|H|L)$/.exec(letters.slice(1));
  if (!variable || !m) return "";
  return `${variable} ${{ HH: "high-high", LL: "low-low", H: "high", L: "low" }[m[1]]}`;
}

function marks(diff: any): Map<string, Row["delta"]> {
  const out = new Map<string, Row["delta"]>();
  for (const [k, list] of Object.entries<any[]>(diff?.added || {})) if (k !== "sheets") for (const o of list) out.set(o.uid, "+");
  for (const c of diff?.changed || []) if (c.type !== "sheet" && !out.has(c.uid)) out.set(c.uid, "~");
  return out;
}

export type Removed = { uid: string; name: string; kind?: string; class?: string };

export function buildLists(sheets: any[], diff: any, removedItems: Removed[] = []): Lists {
  const removedNames = Object.fromEntries(removedItems.map((r) => [r.uid, r.name]));
  const delta = marks(diff);
  const items = new Map<string, any>();
  const sheetOf = new Map<string, string>();
  const lineOfItem = new Map<string, string>();
  const loopsOf = new Map<string, string[]>();
  for (const s of sheets) {
    const dn = s.sheet.drawing_number;
    for (const k of ["items", "lines", "connectors", "boundaries", "signals"]) {
      for (const o of s[k] || []) {
        items.set(o.uid, o);
        sheetOf.set(o.uid, dn);
      }
    }
    for (const ln of s.lines || []) for (const u of ln.path || []) lineOfItem.set(u, ln.line_number || "");
    for (const lp of s.loops || []) for (const m of lp.members || []) loopsOf.set(m.uid, [...(loopsOf.get(m.uid) || []), lp.name]);
  }
  const name = (uid: string | undefined): string => {
    if (!uid) return "";
    const o = items.get(uid);
    return o ? o.tag || o.line_number || o.name || o.class || "" : removedNames[uid] || "";
  };
  const end = (ref: any): string => {
    if (!ref) return "";
    if (ref.line) return `branch of ${name(ref.line)}`;
    return name(ref.item || ref.connector || ref.boundary);
  };
  const row = (uid: string, cells: string[]): Row => ({ uid, delta: delta.get(uid) || "", cells, sheet: sheetOf.get(uid) });
  const all = (k: string) => sheets.flatMap((s) => s[k] || []);
  const gone = (filter: (r: Removed) => boolean) => removedItems.filter(filter);

  const lines = all("lines").map((ln: any) => row(ln.uid, [
    ln.line_number || "", ln.size || "", ln.service || "", ln.spec || "", end(ln.from), end(ln.to),
    (ln.path || []).map(name).join(", "), sheetOf.get(ln.uid) || "",
  ]));
  const isValve = (i: any) => i.kind === "piping_component" && /Valve$/.test(i.class || "");
  const valves = all("items").filter(isValve).map((v: any) => row(v.uid, [
    v.tag || "", v.class, v.size || "", v.actuator || "", v.fail_position || "", v.normal_position || "",
    lineOfItem.get(v.uid) || "", sheetOf.get(v.uid) || "",
  ]));
  for (const r of gone((r) => r.kind === "piping_component" && /Valve$/.test(r.class || ""))) {
    valves.push({ uid: r.uid, delta: "−", cells: [r.name, r.class || "", "", "", "", "", "", ""] });
  }
  const instruments = all("items").filter((i: any) => i.kind === "instrument").map((i: any) => row(i.uid, [
    i.tag || "", /^([A-Z]+)/.exec((i.tag || "").toUpperCase())?.[1] || "", i.location || "",
    i.measures ? (i.measures.item ? name(i.measures.item) : name(i.measures.line)) : "",
    (loopsOf.get(i.uid) || []).join(", "), sheetOf.get(i.uid) || "",
  ]));
  for (const r of gone((r) => r.kind === "instrument")) {
    instruments.push({ uid: r.uid, delta: "−", cells: [r.name, /^([A-Z]+)/.exec(r.name.toUpperCase())?.[1] || "", "", "", "", ""] });
  }
  const ce = all("signals").filter((s: any) => s.purpose === "trip").map((s: any) => row(s.uid, [
    name(s.from), conditionOf(name(s.from)), name(s.to), s.purpose, (loopsOf.get(s.from) || []).join(", "),
  ]));

  const list = (columns: string[], rows: Row[]): List => ({ columns, rows, changed: rows.filter((r) => r.delta).length });
  return {
    lines: list(["Line number", "Size", "Service", "Spec", "From", "To", "In-line items", "Sheet"], lines),
    instruments: list(["Tag", "Function", "Location", "Measures", "Loop", "Sheet"], instruments),
    valves: list(["Tag", "Class", "Size", "Operator", "Fail position", "Normal position", "Line", "Sheet"], valves),
    ce: list(["Cause", "Condition", "Effect", "Action", "Loop"], ce),
  };
}
