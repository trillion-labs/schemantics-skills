// Talks to the local server (cookie auth, same origin).
export type PlantData = {
  name: string;
  index: any;
  sheets: Record<string, any>;
  svg: Record<string, string>;
  diff: any;
  drawings: Record<string, string>;
  unsaved: string[];
  names?: Record<string, string>;
  removed_from?: Record<string, string>;
  removed?: { uid: string; name: string; kind?: string; class?: string; sheet?: string }[];
};

export async function getPlant(): Promise<PlantData> {
  const r = await fetch("/api/plant", { credentials: "same-origin" });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

async function post(path: string, body: unknown): Promise<{ ok: boolean; status: number; data: any }> {
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return { ok: r.ok, status: r.status, data: await r.json().catch(() => ({})) };
  } catch {
    return { ok: false, status: 0, data: { message: "The plant viewer is not running. Start it again with plant-view." } };
  }
}

/** Download a drawing as DEXPI; returns what DEXPI could not carry (empty when everything is in the file). */
export async function exportDexpi(url: string): Promise<{ ok: boolean; notes: string; message?: string }> {
  try {
    const r = await fetch(url);
    if (!r.ok) return { ok: false, notes: "", message: (await r.json().catch(() => ({}))).message || `HTTP ${r.status}` };
    const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || "drawing.dexpi.xml";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return { ok: true, notes: decodeURIComponent(r.headers.get("X-Schemantics-Notes") || "") };
  } catch {
    return { ok: false, notes: "", message: "The plant viewer is not running. Start it again with plant-view." };
  }
}

/** A review change made in the viewer: confirm, fix, mark-area, unmark-area, add-item, insert-in-line. */
export const change = (body: Record<string, unknown>) => post("/api/change", body);
export const undo = () => post("/api/undo", {});
/** Save the changes as the next revision. New errors refuse the save (`new_errors`) unless `accept` gives a reason. */
export const revise = (description: string, accept = "") => post("/api/revise", { description, accept });

export type AskHandlers = { progress(text: string): void; done(text: string): void; error(msg: string): void; conflict(msg: string): void };

/** POST /api/ask and read its event stream until done or error. */
export async function ask(text: string, selection: string[], h: AskHandlers): Promise<void> {
  let r: Response;
  try {
    r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, selection }) });
  } catch (e) {
    return h.error(String(e));
  }
  if (r.status === 409) return h.conflict((await r.json().catch(() => ({}))).message || "");
  if (!r.ok || !r.body) return h.error(`HTTP ${r.status}`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "", ended = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      const ev = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (!ev || !data) continue;
      const d = JSON.parse(data);
      if (ev === "progress") h.progress(d.text);
      else if (ev === "done") { ended = true; h.done(d.text || ""); }
      else if (ev === "error") { ended = true; h.error(d.message); }
    }
    if (done) break;
  }
  if (!ended) h.error("The connection closed before Claude finished.");
}

export function onPlantChanged(cb: () => void): void {
  const es = new EventSource("/api/events");
  es.addEventListener("plant-changed", cb);
}

export async function setStatus(body: { sheet: string; rev: string; status: string; by: string; date?: string; installed_by?: string }) {
  return post("/api/set-status", body);
}
