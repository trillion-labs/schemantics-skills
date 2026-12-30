// Sidebar and right panel rendering (plain DOM, escaped text).
import type { PlantData } from "./api";
import type { Problem } from "./checkPanel";
import { S } from "./strings";

export const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);

export function objName(data: PlantData, uid: string): string {
  if (data.names?.[uid]) return data.names[uid];
  for (const s of Object.values(data.sheets)) {
    for (const k of ["items", "lines", "signals", "connectors", "boundaries"]) {
      const o = (s[k] || []).find((x: any) => x.uid === uid);
      if (o) return o.tag || o.line_number || o.name || o.class || (k === "signals" ? "signal" : uid);
    }
  }
  return uid;
}

export function latestRev(sheet: any): string {
  const revs = sheet?.sheet?.revisions || [];
  return revs.length ? String(revs[revs.length - 1].rev) : "0";
}

export const nextRev = (rev: string) => (/^\d+$/.test(rev) ? String(+rev + 1) : rev + "+");

export type ChangeLine = { verb: string; name: string; detail?: string; uid: string };

export function changeLines(data: PlantData, diff?: any, names?: Record<string, string>): ChangeLine[] {
  const d = diff || data.diff || { added: {}, removed: {}, changed: [] };
  const nameOf = (uid: string) => names?.[uid] || objName(data, uid);
  const out: ChangeLine[] = [];
  for (const [k, list] of Object.entries<any[]>(d.added || {})) if (k !== "sheets") for (const o of list) out.push({ verb: S.added, name: nameOf(o.uid), uid: o.uid });
  for (const c of d.changed || []) if (c.type !== "sheet") out.push({ verb: S.updated, name: nameOf(c.uid), detail: Object.keys(c.fields).join(", "), uid: c.uid });
  for (const [k, list] of Object.entries<any[]>(d.removed || {})) if (k !== "sheets") for (const o of list) out.push({ verb: S.removed, name: nameOf(o.uid), uid: o.uid });
  return out;
}

function changeRow(c: ChangeLine): string {
  return `<li><b>${esc(c.verb)}</b><span class="what"><span class="mono">${esc(c.name)}</span>${
    c.detail ? ` <span class="muted">(${esc(c.detail)})</span>` : ""
  }</span><button class="locate" data-locate="${esc(c.uid)}" aria-label="${esc(S.locate)} ${esc(c.name)}">${esc(S.locate)}</button></li>`;
}

export function renderLeft(el: HTMLElement, data: PlantData, current: string, changes: ChangeLine[], viewing: string | null = null, unsaved: Record<string, number> = {}): void {
  const sheet = data.sheets[current];
  const revs = [...(sheet?.sheet?.revisions || [])].reverse();
  el.innerHTML = `
    <div class="sec">${esc(S.changes)}</div>
    <button class="row ${viewing === null ? "on" : ""}" data-focus="changes">
      <div class="t">${esc(S.currentChange)}</div>
      <div class="s ${changes.length ? "rev" : ""}">${changes.length ? esc(`${changes.length} · ${S.nextRev(nextRev(latestRev(sheet)))}`) : esc(S.noChange)}</div>
    </button>
    ${revs.map((r: any) => `<button class="row ${viewing === String(r.rev) ? "on" : ""}" data-rev="${esc(r.rev)}" aria-pressed="${viewing === String(r.rev)}"><div class="t">${esc(S.rev(r.rev))} <span class="muted">· ${esc(r.status)}</span></div><div class="s">${esc(r.description || "")} ${esc(r.date)}</div></button>`).join("")}
    <div class="sec">${esc(S.sheets)}</div>
    <button class="newbtn" data-import>+ ${esc(S.importDrawing)}</button>
    ${Object.entries(data.sheets).map(([uid, s]) => `<button class="row mono ${uid === current ? "on" : ""}" data-sheet="${esc(uid)}">${esc(s.sheet.drawing_number)}<div class="s" style="font-family:var(--sans)">${esc(s.sheet.title || "")}</div>${unsaved[uid] ? `<div class="s rev" style="font-family:var(--sans)" data-testid="sheet-unsaved">${esc(S.unsavedOnSheet(unsaved[uid]))}</div>` : ""}</button>`).join("")}`;
}

const LIFECYCLE = ["draft", "issued-for-review", "issued-for-approval", "approved", "issued-for-construction", "as-built"];

/** The statuses a revision can move to next (forward only; going back is done with a reason, from the CLI). */
export function nextSteps(status: string): string[] {
  const i = LIFECYCLE.indexOf(status);
  if (i < 0) return [];
  return LIFECYCLE.slice(Math.max(i + 1, LIFECYCLE.indexOf("approved"))).filter((s) => s !== "issued-for-approval");
}

/** Who approved, installed and verified a revision, in one line. */
export function whoLine(r: any): string {
  const parts: string[] = [];
  for (const a of r?.approvals || []) parts.push(S.approvedBy(a.by));
  if (r?.installed_date) parts.push(S.installedOn(r.installed_date, r.installed_by));
  if (r?.verified_by) parts.push(S.verifiedBy(r.verified_by));
  return parts.join(" · ");
}

/** The revision that shows the plant as built, or null. */
export function asBuiltRev(revisions: any[]): string | null {
  const r = [...(revisions || [])].reverse().find((x) => x.status === "as-built");
  return r ? String(r.rev) : null;
}

/** The new errors that stopped a save, and the box for the engineer's reason to save anyway. */
function newErrorsBox(refused: Problem[]): string {
  return `<div class="card newerrors" data-testid="new-errors" role="group" aria-label="${esc(S.newErrorsTitle(refused.length))}">
    <b>${esc(S.newErrorsTitle(refused.length))}</b>
    <ul class="chg">${refused.map((p) => `<li><span class="what">${esc(p.message)} <span class="muted small mono">${esc(p.sheet)}</span></span><button type="button" class="locate" data-locate="${esc(p.uid)}" data-locate-sheet="${esc(p.sheet)}" aria-label="${esc(S.locate)} ${esc(p.name)}">${esc(S.locate)}</button></li>`).join("")}</ul>
    <p class="muted small">${esc(S.newErrorsHelp)}</p>
    <input id="acceptReason" class="field" aria-label="${esc(S.acceptReason)}" placeholder="${esc(S.acceptReason)}">
  </div>`;
}

const acceptedLine = (r: any) => (r?.accepted_errors ? S.acceptedErrors(r.accepted_errors.errors.length, r.accepted_errors.reason) : "");

/** `refused`: the new errors that stopped the last save, while they still hold. */
export function renderRight(el: HTMLElement, data: PlantData, current: string, changes: ChangeLine[], refused: Problem[] = []): void {
  const sheet = data.sheets[current];
  const revs = [...(sheet?.sheet?.revisions || [])].reverse();
  el.innerHTML = `
    <h2 class="mono">${esc(sheet?.sheet?.drawing_number)}</h2>
    <div class="muted">${esc(sheet?.sheet?.title || "")}</div>
    ${(() => { const b = asBuiltRev(sheet?.sheet?.revisions); return b === null ? "" : `<div class="small" data-testid="as-built">${esc(S.asBuiltRev(b))}</div>`; })()}
    <h3>${esc(S.whatChanged)}</h3>
    <div class="card">${
      changes.length
        ? `<ul class="chg" data-testid="changes">${changes.map(changeRow).join("")}</ul>`
        : `<span class="muted">${esc(S.nothingChanged)}</span>`
    }</div>
    <form id="saveForm" class="actions" novalidate>
      ${changes.length ? `<input id="revDesc" class="field" aria-label="${esc(S.revisionDescription)}" placeholder="${esc(S.revisionDescription)}">` : ""}
      ${changes.length && refused.length ? newErrorsBox(refused) : ""}
      <button class="primary" type="submit" id="saveRev" ${changes.length ? "" : "disabled"}>${esc(changes.length && refused.length ? S.saveWithReason : S.saveAsRevision)}</button>
    </form>
    <div class="actions">
      <a id="export" class="pill" style="text-align:center;padding:6px" href="/api/export/${esc(current)}" download>${esc(S.exportDexpi)}</a>
    </div>
    <h3>${esc(S.revisions)}</h3>
    <table><thead><tr><th>Rev</th><th>${esc(S.date)}</th><th>${esc(S.status)}</th><th>${esc(S.description)}</th></tr></thead>
    <tbody>${revs.map((r: any) => `<tr><td class="mono">${esc(r.rev)}</td><td class="nowrap">${esc(r.date)}</td><td>${esc(r.status)}${whoLine(r) ? `<div class="muted small">${esc(whoLine(r))}</div>` : ""}</td><td>${esc(r.description || "")}${acceptedLine(r) ? `<div class="muted small">${esc(acceptedLine(r))}</div>` : ""}</td></tr>`).join("")}</tbody></table>`;
}

export function renderRevisionPanel(el: HTMLElement, data: PlantData, current: string, rev: any, lines: ChangeLine[]): void {
  const sheet = data.sheets[current];
  el.innerHTML = `
    <h2 class="mono">${esc(sheet?.sheet?.drawing_number)}</h2>
    <div class="muted">${esc(S.rev(rev.rev))} · ${esc(recordOf(sheet, rev.rev).status || rev.status)} · ${esc(rev.date)}</div>
    <p>${esc(rev.description || "")}</p>
    ${acceptedCard(recordOf(sheet, rev.rev))}
    <h3>${esc(rev.previous === null ? S.firstRevision : S.changedIn(rev.rev, rev.previous))}</h3>
    <div class="card">${
      lines.length
        ? `<ul class="chg" data-testid="changes">${lines.map(changeRow).join("")}</ul>`
        : `<span class="muted">${esc(rev.previous === null ? S.firstRevisionBody : S.nothingChangedIn)}</span>`
    }</div>
    ${statusForm(sheet, rev.rev)}
    <div class="actions"><button id="backToCurrent">${esc(S.backToCurrent)}</button></div>`;
}

function acceptedCard(r: any): string {
  if (!r.accepted_errors) return "";
  return `<div class="card" data-testid="accepted-errors"><b>${esc(acceptedLine(r))}</b>
    <ul class="chg">${r.accepted_errors.errors.map((e: any) => `<li><span class="what">${esc(e.message)}</span></li>`).join("")}</ul></div>`;
}

/** The current record of a revision (its status may have moved on since the revision was saved). */
function recordOf(sheet: any, rev: string): any {
  return (sheet?.sheet?.revisions || []).find((r: any) => String(r.rev) === String(rev)) || {};
}

function statusForm(sheet: any, rev: string): string {
  const r = recordOf(sheet, rev);
  const who = whoLine(r);
  const steps = nextSteps(r.status);
  return `<h3>${esc(S.statusTitle)}</h3>
    <div class="card" data-testid="status-card"><div><b>${esc(r.status || "")}</b>${who ? `<div class="muted small">${esc(who)}</div>` : ""}</div>
    ${steps.length ? `<form id="statusForm" class="stack" data-rev="${esc(rev)}">
      <label class="small">${esc(S.nextStep)} <select id="stStatus" class="field">${steps.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("")}</select></label>
      <input id="stBy" class="field" required aria-label="${esc(S.byWhom)}" placeholder="${esc(S.byWhom)}">
      <input id="stDate" class="field" type="date" aria-label="${esc(S.stepDate)}">
      <input id="stInstalledBy" class="field" aria-label="${esc(S.installedBy)}" placeholder="${esc(S.installedBy)}">
      <button class="primary" type="submit" id="recordStatus">${esc(S.recordStep)}</button>
    </form>` : ""}</div>`;
}
