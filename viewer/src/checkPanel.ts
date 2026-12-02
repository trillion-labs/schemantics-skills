// The right panel while Check is on: problems like a compiler's errors and warnings, each with Locate.
import { esc } from "./panel";
import { S } from "./strings";

export type Problem = { rule: string; severity: "error" | "warning" | "info"; sheet: string; uid: string; name: string; message: string; new: boolean };

export function renderCheckPanel(el: HTMLElement, problems: Problem[], counts: Record<string, number>, newOnly: boolean): void {
  const shown = newOnly ? problems.filter((p) => p.new) : problems;
  const row = (p: Problem) => `<li class="prob ${p.severity}" data-testid="problem">
    <span class="sev">${esc(S.severity[p.severity])}</span>
    <span class="what">${p.new ? `<b class="newbadge">${esc(S.checkNew)}</b> ` : ""}${esc(p.message)} <span class="muted small mono">${esc(p.rule)} · ${esc(p.sheet)}</span></span>
    <button class="locate" data-locate="${esc(p.uid)}" data-locate-sheet="${esc(p.sheet)}" aria-label="${esc(S.locate)} ${esc(p.name)}">${esc(S.locate)}</button></li>`;
  const section = (sev: Problem["severity"]) => {
    const list = shown.filter((p) => p.severity === sev);
    if (!list.length) return "";
    const body = `<ul class="probs">${list.map(row).join("")}</ul>`;
    return sev === "info"
      ? `<details><summary>${esc(S.severityTitle.info)} (${list.length})</summary>${body}</details>`
      : `<h3>${esc(S.severityTitle[sev])} (${list.length})</h3>${body}`;
  };
  const fresh = problems.filter((p) => p.new && p.severity !== "info").length;
  el.innerHTML = `
    <h2>${esc(S.checkTitle)}</h2>
    <div class="card checksum ${counts.error ? "bad" : "good"}" data-testid="check-summary">
      <div><b>${counts.error}</b> ${esc(S.checkErrors)} · <b>${counts.warning}</b> ${esc(S.checkWarnings)} · <b>${counts.info}</b> ${esc(S.checkNotes)}</div>
      <div class="small">${esc(fresh ? S.checkIntroduced(fresh) : S.checkNothingNew)}</div>
    </div>
    <label class="only"><input type="checkbox" id="checkNewOnly" ${newOnly ? "checked" : ""}> ${esc(S.checkNewOnly)}</label>
    ${shown.length ? section("error") + section("warning") + section("info") : `<p class="muted">${esc(S.checkClean)}</p>`}
    <div class="actions"><button id="checkClose">${esc(S.checkClose)}</button></div>`;
}
