// Import a drawing from the viewer: DEXPI files import directly; scans and PDFs go to Claude.
export type ImportKind = "dexpi" | "scan" | "unsupported";

export function importKind(filename: string): ImportKind {
  const ext = /\.([a-z0-9]+)$/i.exec(filename)?.[1]?.toLowerCase() || "";
  if (ext === "xml" || ext === "dexpi") return "dexpi";
  if (["pdf", "png", "jpg", "jpeg", "tif", "tiff"].includes(ext)) return "scan";
  return "unsupported";
}

export async function importDexpi(file: File, unit: string, drawing: string) {
  return send("/api/import", file, { "X-Unit": encodeURIComponent(unit), "X-Drawing": encodeURIComponent(drawing) });
}

export async function saveToInbox(file: File) {
  return send("/api/inbox", file, {});
}

async function send(path: string, file: File, headers: Record<string, string>): Promise<{ ok: boolean; data: any }> {
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream", "X-Filename": encodeURIComponent(file.name), ...headers },
      body: file,
    });
    return { ok: r.ok, data: await r.json().catch(() => ({ message: `HTTP ${r.status}` })) };
  } catch {
    return { ok: false, data: { message: "The plant viewer is not running. Start it again with plant-view." } };
  }
}
