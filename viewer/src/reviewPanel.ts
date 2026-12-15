// Review mode: the right panel (what is left to confirm, how far the review has got) and the small menus that open
// on the drawing.
import { esc } from "./panel";
import { reviewItems, reviewProgress, subsystemText, type Area, type ReviewItem } from "./review";
import { S } from "./strings";

export type ReviewFilter = "open" | "all" | "areas";

const pretty = (cls: string) => cls.replace(/([a-z])([A-Z])/g, "$1 $2");
const pct = (c: number) => `${Math.round(c * 100)}%`;

export function renderReviewPanel(el: HTMLElement, sheet: any, filter: ReviewFilter, current: string | null, by: string): void {
  const list = reviewItems(sheet);
  const p = reviewProgress(sheet);
  const areas: Area[] = sheet?.review_areas || [];
  const tab = (f: ReviewFilter, label: string) => `<button data-review-filter="${f}" aria-pressed="${filter === f}">${esc(label)}</button>`;
  const row = (i: ReviewItem) => `<li class="rrow${i.uid === current ? " cur" : ""}${i.confirmed ? " done" : ""}" data-review-row="${esc(i.uid)}" data-testid="review-row">
      <span class="rname">${esc(i.name)}</span><span class="rcls">${esc(pretty(i.cls))} · ${pct(i.confidence)}</span>
      ${i.confirmed ? `<span class="muted small">${esc(S.reviewConfirmed)}</span>` : `<button data-review-confirm="${esc(i.uid)}">${esc(S.reviewConfirm)}</button>`}</li>`;
  const areaRow = (a: Area) => `<li class="rrow" data-review-area="${esc(a.uid)}" data-testid="review-area-row">
      <span class="rname ${a.state}">${esc(a.state === "reviewed" ? S.reviewReviewed : S.reviewUnreadable)}</span>
      <span class="rcls">${esc(a.note || (a.by ? S.reviewMarkedBy(a.by) : ""))}</span>
      <button data-review-unmark="${esc(a.uid)}">${esc(S.reviewRemove)}</button></li>`;
  let body: string;
  if (filter === "areas") body = areas.length ? areas.map(areaRow).join("") : `<li class="muted small">${esc(S.reviewNoAreas)}</li>`;
  else {
    const shown = filter === "open" ? list.filter((i) => !i.confirmed || i.uid === current) : list;
    body = shown.length ? shown.map(row).join("") : `<li class="muted small">${esc(list.length ? S.reviewAllConfirmed : S.reviewNothingRead)}</li>`;
  }
  el.innerHTML = `
    <h2>${esc(S.reviewTitle)} <span class="muted">(${p.total - p.confirmed} ${esc(S.reviewOf)} ${p.total})</span></h2>
    <div class="rbar"><i style="width:${p.total ? (100 * p.confirmed) / p.total : 0}%"></i></div>
    <p class="small muted" data-testid="review-progress">${esc(S.reviewProgress(p.confirmed, p.total, p.reviewedPct, p.unreadable))}</p>
    <form id="reviewByForm" class="rby"><label>${esc(S.reviewYourName)} <input id="reviewBy" autocomplete="name" value="${esc(by)}" placeholder="${esc(S.reviewNamePlaceholder)}"></label></form>
    <div class="seg" role="group" aria-label="${esc(S.reviewTitle)}">${tab("open", S.reviewToConfirm)}${tab("all", S.reviewAll)}${tab("areas", S.reviewAreas)}</div>
    <p class="small muted">${esc(S.reviewKeys)}</p>
    <ul class="rlist">${body}</ul>
    <div class="actions"><button id="reviewClose">${esc(S.reviewClose)}</button></div>`;
}

/** Menu for an item clicked on the drawing. */
export function itemMenu(i: ReviewItem): string {
  const sub = subsystemText(i.subsystem);
  return `<b>${esc(i.name)}</b><span class="muted small">${esc(pretty(i.cls))} · ${esc(S.reviewReadWith(pct(i.confidence)))}</span>${sub ? `<span class="small" data-testid="item-subsystem">${esc(sub)}</span>` : ""}
    <div class="row">${i.confirmed ? `<span class="small">${esc(S.reviewConfirmed)}</span>` : `<button class="primary" data-menu="confirm">${esc(S.reviewConfirm)}</button>`}
    <button data-menu="fix">${esc(S.reviewFix)}</button></div>`;
}

export function fixMenu(i: ReviewItem): string {
  return `<b>${esc(S.reviewFixTitle(i.name))}</b><input id="fixTag" aria-label="${esc(S.reviewTag)}" value="${esc(i.name)}">
    <div class="row"><button class="primary" data-menu="fix-save">${esc(S.reviewSaveConfirm)}</button><button data-menu="close">${esc(S.cancel)}</button></div>`;
}

/** Menu for a box dragged on the drawing. */
export function areaMenu(): string {
  return `<b>${esc(S.reviewThisArea)}</b>
    <div class="row"><button data-menu="reviewed">${esc(S.reviewReviewed)}</button><button data-menu="unreadable">${esc(S.reviewUnreadable)}</button></div>
    <input id="areaNote" placeholder="${esc(S.reviewNote)}" aria-label="${esc(S.reviewNote)}">
    <div class="row"><button data-menu="add">${esc(S.reviewAddHere)}</button><button data-menu="close">${esc(S.cancel)}</button></div>`;
}

export const EQUIPMENT = ["Tank", "Vessel", "Pump", "CentrifugalPump", "Compressor", "HeatExchanger", "Heater", "Filter", "Fan", "Blower"];
export const VALVES = ["GateValve", "GlobeValve", "BallValve", "ButterflyValve", "PlugValve", "NeedleValve", "AngleValve", "CheckValve", "OperatedValve", "SafetyValveOrFitting"];

export function addMenu(kind: string, lines: string[]): string {
  const opt = (v: string, label: string, on: boolean) => `<option value="${esc(v)}"${on ? " selected" : ""}>${esc(label)}</option>`;
  const classes = kind === "equipment" ? EQUIPMENT : kind === "valve" ? VALVES : [];
  return `<b>${esc(S.reviewAddTitle)}</b>
    <select id="addKind" aria-label="${esc(S.reviewKind)}">${opt("instrument", S.reviewInstrument, kind === "instrument")}${opt("valve", S.reviewValve, kind === "valve")}${opt("equipment", S.reviewEquipment, kind === "equipment")}</select>
    ${classes.length ? `<select id="addClass" aria-label="${esc(S.reviewType)}">${classes.map((c) => opt(c, pretty(c), false)).join("")}</select>` : ""}
    ${kind === "valve" ? (lines.length
      ? `<select id="addLine" aria-label="${esc(S.reviewLine)}">${lines.map((l) => opt(l, l, false)).join("")}</select>`
      : `<span class="small muted">${esc(S.reviewNoLines)}</span>`) : ""}
    <input id="addTag" aria-label="${esc(S.reviewTag)}" placeholder="${esc(S.reviewTagPlaceholder)}">
    <div class="row"><button class="primary" data-menu="add-save">${esc(S.reviewAdd)}</button><button data-menu="close">${esc(S.cancel)}</button></div>`;
}
