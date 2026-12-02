// The right panel while Play mode is on: the scenario (valves, trips), what it causes, and the revision compare.
import type { PlayResult } from "./play";
import { esc } from "./panel";
import { S } from "./strings";

export type CompareState = { against: string | null; rows: { name: string; before: string; after: string }[] | null };

export function renderPlayPanel(el: HTMLElement, sheet: any, r: PlayResult, trips: string[], cmp: CompareState): void {
  const items: Map<string, any> = new Map((sheet.items || []).map((i: any) => [i.uid, i]));
  const count = (f: string) => [...r.lineFlow.values()].filter((x) => x === f).length;
  const cut = [...r.lineFlow].filter(([, f]) => f !== "full");
  const valveRows = [...r.valves.entries()]
    .map(([uid, v]) => ({ uid, v, tag: items.get(uid)?.tag || items.get(uid)?.class || uid }))
    .sort((a, b) => Number(a.v.open) - Number(b.v.open) || a.tag.localeCompare(b.tag));
  const why = (w: string) => (w === "assumed" ? S.playAssumed : w === "drawing" ? S.playFromDrawing : w === "you" ? S.playYou : w);
  el.innerHTML = `
    <h2>${esc(S.playTitle)}</h2>
    <p class="muted small">${esc(S.playNote)}</p>
    <div class="card playsum" data-testid="play-summary">
      <div><b>${count("full")}</b> ${esc(S.playFull)} · <b>${count("partial")}</b> ${esc(S.playPartial)} · <b>${count("none")}</b> ${esc(S.playNone)}</div>
      ${cut.length ? `<div>${esc(S.playCut)}: ${cut.map(([uid]) => `<button class="link" data-locate="${esc(uid)}">${esc(r.lineNames.get(uid) || uid)}</button>`).join(", ")}</div>` : ""}
      ${r.noFlow.length
        ? `<div class="noflow">${esc(S.playNoFlow)}: ${r.noFlow.map((e) => `<button class="link" data-locate="${esc(e.uid)}">${esc(e.name)}</button>`).join(", ")}</div>`
        : `<div class="muted">${esc(S.playAllFed)}</div>`}
    </div>
    <h3>${esc(S.playTrips)}</h3>
    ${r.tripsAvailable.length
      ? `<div class="trips">${r.tripsAvailable.map((t) => `<button data-trip="${esc(t.tag)}" aria-pressed="${trips.includes(t.tag)}">${esc(S.playTrip)} ${esc(t.tag)}</button>`).join("")}</div>`
      : `<p class="muted small">${esc(S.playNoTrips)}</p>`}
    <h3>${esc(S.playValves)} <span class="muted">${valveRows.length}</span></h3>
    <ul class="valves" data-testid="play-valves">${valveRows.map(({ uid, v, tag }) => `
      <li class="${v.open ? "" : "shut"}"><span class="mono">${esc(tag)}</span><span class="muted small">${esc(why(v.why))}</span>
      <button data-valve="${esc(tag)}" data-open="${v.open}" aria-label="${esc(v.open ? S.playClose : S.playOpen)} ${esc(tag)}">${esc(v.open ? S.playOpenState : S.playClosedState)}</button></li>`).join("")}</ul>
    <h3>${esc(S.playCompare)}</h3>
    ${cmp.against === null
      ? `<p class="muted small">${esc(S.playNoPrevious)}</p>`
      : cmp.rows === null
        ? `<button id="playCompare">${esc(S.playCompareWith(cmp.against))}</button>`
        : cmp.rows.length
          ? `<ul class="chg" data-testid="play-compare">${cmp.rows.map((d) => `<li><b>${esc(d.name)}</b><span class="what">${esc(S.rev(cmp.against!))}: ${esc(d.before)} → ${esc(S.now)}: ${esc(d.after)}</span></li>`).join("")}</ul>`
          : `<p data-testid="play-compare" class="muted">${esc(S.playSame(cmp.against))}</p>`}
    <div class="actions"><button id="playReset">${esc(S.playReset)}</button><button id="playStop">${esc(S.playStop)}</button></div>`;
}
