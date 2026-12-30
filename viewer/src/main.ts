import "./tokens.css";
import { ask, change, exportDexpi, getPlant, onPlantChanged, revise, setStatus, undo, type PlantData } from "./api";
import { chatReduce, initialChat, type ChatEvent, type ChatState } from "./chat";
import { boxOf, changedUids, clusters, diffForSheet, PanZoom, selectionFromClick, type Box } from "./drawing";
import { keepTyped } from "./keepTyped";
import { asBuiltRev, changeLines, esc, latestRev, nextRev, objName, renderLeft, renderRevisionPanel, renderRight } from "./panel";
import { S } from "./strings";
import { createView3D } from "./view3d";
import { latestOnly } from "./latest";
import { asDrawers, gridColumns, loadPanels, savePanels } from "./layout";
import { buildLists, type Lists } from "./lists";
import { importDexpi, importKind, saveToInbox } from "./importer";
import { compareRuns, runPlay, type PlayResult, type Scenario } from "./play";
import { renderPlayPanel, type CompareState } from "./playPanel";
import { renderCheckPanel, type Problem } from "./checkPanel";
import { boxFromDrag, nextToReview, reviewItems, type ReviewItem } from "./review";
import { addMenu, areaMenu, fixMenu, itemMenu, renderReviewPanel, type ReviewFilter } from "./reviewPanel";

const $ = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const SVGNS = "http://www.w3.org/2000/svg";

let data: PlantData | null = (window as any).__PLANT__ ?? null;
let current = "";
/** Unsaved changes on the sheet being shown (the server's diff covers the whole plant). */
function sheetDiff(): any {
  if (!data || !data.sheets[current]) return { added: {}, changed: [], removed: {} };
  const removedSheet = Object.fromEntries((data.removed || []).map((r: any) => [r.uid, r.sheet]));
  return diffForSheet(data.diff, data.sheets[current], current, removedSheet);
}
/** The new errors that stopped the last save, and the change they were found in. */
let refused: { errors: Problem[]; change: string } | null = null;
const changeKey = () => JSON.stringify(data?.diff ?? null);
let selection: string[] = [];
let chat: ChatState = initialChat;
let lastChange = "";
let sheetSize = { w: 1000, h: 707 };
let viewing: string | null = null; // a revision number while looking at an earlier revision
let wanted: string | null = null; // the revision last asked for, set at the click (it may still be loading)
let revView: any = null;

const inner = $("inner"), wrap = $("wrap");
const pz = new PanZoom(wrap, inner, () => sheetSize);

// ---------- static text ----------
$("openIn").textContent = S.openInSchemantics;

// ---------- side panels ----------
const panels = loadPanels(innerWidth);
const PANEL_ICON = {
  left: `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2"/><line x1="6" y1="2.5" x2="6" y2="13.5"/></svg>`,
  right: `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="2.5" width="13" height="11" rx="2"/><line x1="10" y1="2.5" x2="10" y2="13.5"/></svg>`,
};
function layoutPanels() {
  const app = document.querySelector(".app") as HTMLElement;
  app.style.gridTemplateColumns = gridColumns(panels, innerWidth);
  app.classList.toggle("drawers", asDrawers(innerWidth));
  $("left").hidden = !panels.left;
  $("right").hidden = !panels.right;
  for (const side of ["left", "right"] as const) {
    const b = $(side === "left" ? "toggleLeft" : "toggleRight");
    const open = panels[side];
    b.innerHTML = PANEL_ICON[side];
    b.setAttribute("aria-expanded", String(open));
    const label = side === "left" ? (open ? S.hideLeft : S.showLeft) : open ? S.hideRight : S.showRight;
    b.setAttribute("aria-label", label);
    b.title = label;
  }
}
for (const side of ["left", "right"] as const) {
  $(side === "left" ? "toggleLeft" : "toggleRight").addEventListener("click", () => {
    panels[side] = !panels[side];
    savePanels(panels);
    layoutPanels();
    requestAnimationFrame(() => pz.fit()); // the drawing takes the new space
  });
}
layoutPanels();
window.addEventListener("resize", layoutPanels);
$("tabDrawing").textContent = S.drawing;
$("tabTopology").textContent = S.topology;
$("tabPlant").textContent = S.plant3d;
$("tabLists").textContent = S.lists;
$("illus").textContent = S.illustrative;
$("hint3d").textContent = S.hint3d;
const DEFAULT_TAB = "topology"; // the view a plant opens in
let tab: "drawing" | "topology" | "plant" | "lists" = DEFAULT_TAB;
let listKey: keyof Lists = "lines";
let checking = false;
let checkNewOnly = false;
let checkData: { counts: Record<string, number>; problems: Problem[] } | null = null;
let playing = false;
let scenario: Scenario = { valves: {}, trips: [] };
let playRun: PlayResult | null = null;
let compare: CompareState = { against: null, rows: null };
let changedOnly = false;
const view3d = createView3D($("view3d"), (uid, add) => {
  if (playing && uid && playRun?.valves.has(uid)) return toggleValve(uid);
  selection = uid ? (add ? [...new Set([...selection, uid])] : [uid]) : [];
  renderChips();
  show3d();
});
$("tabs").addEventListener("click", (e) => {
  const b = (e.target as Element).closest<HTMLElement>("[data-tab]");
  if (!b) return;
  setTab(b.dataset.tab as typeof tab);
  render(true);
});

function setTab(next: typeof tab) {
  tab = next;
  for (const x of $("tabs").querySelectorAll<HTMLElement>("[data-tab]")) x.setAttribute("aria-pressed", String(x.dataset.tab === tab));
}

function show3d() {
  const is3d = tab === "topology" || tab === "plant";
  $("wrap").hidden = tab !== "drawing";
  $("view3d").hidden = !is3d;
  $("lists").hidden = tab !== "lists";
  $("illus").hidden = tab !== "plant";
  $("hint3d").hidden = !is3d;
  $("fit").hidden = tab !== "drawing";
  if (tab === "lists") renderLists();
  if (!is3d || !data || !data.sheets[current]) return view3d.hide();
  const sheet = revView ? revView.sheet : data.sheets[current];
  view3d.show(tab as "topology" | "plant", sheet, {
    svg: revView ? revView.svg : data.svg[current] || "",
    image: revView ? undefined : data.drawings[current],
    aspect: sheetSize.h / sheetSize.w,
    changed: changedUids(revView ? revView.diff : sheetDiff()),
    removed: revView?.removed || [],
    selection,
    play: playing && playRun
      ? { lineFlow: playRun.lineFlow, closed: new Set([...playRun.valves].filter(([, v]) => !v.open).map(([u]) => u)) }
      : null,
  });
}
$("fit").textContent = S.fit;
$("playBtn").textContent = S.play;
$("checkBtn").textContent = S.check;
$("reviewBtn").textContent = S.review;
$("legend").innerHTML = `<span class="key cloudkey"></span>${esc(S.legendChanged)}<span class="key removedkey"></span>${esc(S.legendRemoved)}`;
$("fit").onclick = () => pz.fit();
const askBox = $<HTMLTextAreaElement>("ask");
askBox.placeholder = S.askPlaceholder;
$("send").setAttribute("aria-label", S.send);

function toast(msg: string) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.add("on");
  setTimeout(() => t.classList.remove("on"), 2600);
}

// ---------- drawing ----------
function drawSheet(keepView: boolean) {
  if (!data) return;
  const sheet = data.sheets[current];
  const svgText = revView ? revView.svg : data.svg[current] || "";
  const diff = revView ? revView.diff : sheetDiff();
  const vb = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svgText);
  sheetSize = vb ? { w: +vb[1], h: +vb[2] } : { w: 1000, h: 707 };
  inner.style.width = sheetSize.w + "px";
  inner.style.height = sheetSize.h + "px";
  const img = data.drawings[current] ? `<img alt="${esc(sheet.sheet.drawing_number)}" src="${esc(data.drawings[current])}">` : "";
  inner.innerHTML = img + svgText;
  inner.classList.toggle("on-scan", !!img); // the read model is drawn faintly over the original sheet
  const svg = inner.querySelector("svg");
  if (!svg) return;
  svg.setAttribute("data-testid", "sheet-svg");
  const changed = changedUids(diff);
  const boxes: Box[] = [];
  const W = sheetSize.w, H = sheetSize.h;
  const items: Record<string, any> = Object.fromEntries((sheet.items || []).map((i: any) => [i.uid, i]));
  for (const uid of changed) {
    const g = svg.querySelector<SVGGraphicsElement>(`g[data-uid="${CSS.escape(uid)}"]`);
    g?.classList.add("changed");
    let b: Box | null = null;
    try {
      const bb = g?.getBBox();
      if (bb && bb.width + bb.height > 0) b = { x0: bb.x, y0: bb.y, x1: bb.x + bb.width, y1: bb.y + bb.height };
    } catch { /* not rendered */ }
    if (!b && items[uid]) {
      const [x0, y0, x1, y1] = items[uid].position.bbox;
      b = { x0: x0 * W, y0: y0 * H, x1: x1 * W, y1: y1 * H };
    }
    if (b) boxes.push(b);
  }
  const pad = W * 0.01;
  const rev = revView ? revView.rev : nextRev(latestRev(sheet));
  for (const r of revView?.removed || []) {
    const b = boxOf(r.bbox, W, H);
    const ghost = document.createElementNS(SVGNS, "g");
    ghost.setAttribute("class", "removed");
    ghost.setAttribute("data-ghost", r.uid);
    ghost.setAttribute("data-testid", "removed-item");
    const rect = document.createElementNS(SVGNS, "rect");
    rect.setAttribute("x", String(b.x0)); rect.setAttribute("y", String(b.y0));
    rect.setAttribute("width", String(b.x1 - b.x0)); rect.setAttribute("height", String(b.y1 - b.y0));
    const label = document.createElementNS(SVGNS, "text");
    label.setAttribute("x", String((b.x0 + b.x1) / 2)); label.setAttribute("y", String(b.y0 - 3));
    label.textContent = r.name;
    ghost.append(rect, label);
    svg.appendChild(ghost);
    boxes.push(b);
  }
  // Changed parts are drawn in red where they are (CSS: g.changed); each group of them gets a revision triangle.
  for (const c of clusters(boxes, pad)) {
    const tx = c.x1 + 8, ty = c.y0 - 6;
    const tri = document.createElementNS(SVGNS, "path");
    tri.setAttribute("data-testid", "revision-mark");
    tri.setAttribute("class", "delta");
    tri.setAttribute("d", `M${tx},${ty - 8} L${tx + 8},${ty + 6} L${tx - 8},${ty + 6} Z`);
    const t = document.createElementNS(SVGNS, "text");
    t.setAttribute("class", "deltatxt");
    t.setAttribute("x", String(tx));
    t.setAttribute("y", String(ty + 1.5));
    t.textContent = rev;
    svg.append(tri, t);
  }
  for (const uid of selection) svg.querySelector(`g[data-uid="${CSS.escape(uid)}"]`)?.classList.add("sel");
  if (playing && playRun) {
    svg.classList.add("playing");
    for (const [uid, f] of playRun.lineFlow) svg.querySelector(`g[data-uid="${CSS.escape(uid)}"]`)?.classList.add(`flow-${f}`);
    for (const [uid, v] of playRun.valves) if (!v.open) svg.querySelector(`g[data-uid="${CSS.escape(uid)}"]`)?.classList.add("shut");
  }
  if (reviewing && !revView) drawReviewMarks(svg, sheet, W, H);
  if (!keepView) requestAnimationFrame(() => pz.fit());
}

wrap.addEventListener("click", (e) => {
  if (pz.dragging) return;
  if (reviewing && reviewClick(e)) return;
  const uid = selectionFromClick(e.target as Element);
  if (playing && uid && playRun?.valves.has(uid)) return toggleValve(uid);
  selection = uid ? (e.shiftKey ? [...new Set([...selection, uid])] : [uid]) : [];
  inner.querySelectorAll("g.sel").forEach((g) => g.classList.remove("sel"));
  for (const u of selection) inner.querySelector(`g[data-uid="${CSS.escape(u)}"]`)?.classList.add("sel");
  renderChips();
});

function renderChips() {
  $("chips").innerHTML = selection.length && data
    ? `<span>${esc(S.selected)}: ${selection.map((u) => esc(objName(data!, u))).join(", ")}</span>`
    : "";
}

// ---------- chrome ----------
function render(keepView = false) {
  const state = $("state");
  if (!data) {
    state.textContent = S.loading;
    return;
  }
  const uids = Object.keys(data.sheets);
  $("crumb").textContent = `/ ${data.name}`;
  if (!uids.length) {
    state.innerHTML = `<div class="emptybox"><p>${esc(S.empty)}</p><button class="primary" data-import>${esc(S.importDrawing)}</button></div>`;
    inner.innerHTML = "";
    $("left").innerHTML = "";
    $("right").innerHTML = "";
    $("revPill").textContent = "";
    return;
  }
  state.textContent = "";
  if (!data.sheets[current]) current = uids[0];
  const sheet = data.sheets[current];
  $("crumb").textContent = `/ ${data.name} / ${sheet.sheet.drawing_number}`;
  const changes = changeLines(data, sheetDiff());
  const pill = $("revPill");
  const rev = latestRev(sheet);
  pill.textContent = revView ? S.viewing(revView.rev) : changes.length ? S.nextRev(nextRev(rev)) : S.rev(rev);
  pill.className = "pill " + (revView ? "" : changes.length ? "rev" : "live");
  const removedSheet = Object.fromEntries((data.removed || []).map((r: any) => [r.uid, r.sheet]));
  const unsavedBySheet = Object.fromEntries(
    Object.entries(data.sheets).map(([uid, s]) => [uid, changeLines(data!, diffForSheet(data!.diff, s, uid, removedSheet)).length]),
  );
  renderLeft($("left"), data, current, changes, viewing, unsavedBySheet);
  const revNums = (sheet.sheet.revisions || []).map((r: any) => String(r.rev)).reverse();
  const built = asBuiltRev(sheet.sheet.revisions);
  $("revSeg").innerHTML = [`<button data-rev-seg="" aria-pressed="${viewing === null}">${esc(S.now)}</button>`,
    ...(built !== null && built !== revNums[0]
      ? [`<button data-rev-seg="${esc(built)}" data-testid="show-as-built" title="${esc(S.asBuiltRev(built))}">${esc(S.asBuilt)}</button>`]
      : []),
    ...revNums.map((n: string) => `<button data-rev-seg="${esc(n)}" aria-pressed="${viewing === n}">${esc(S.rev(n))}</button>`)].join("");
  // a reload can land while someone is typing into the panel: keep what they typed
  keepTyped($("right"), () => {
    if (reviewing) {
      renderReviewPanel($("right"), revView ? revView.sheet : sheet, reviewFilter, reviewCur, reviewer());
    } else if (checking && checkData) {
      renderCheckPanel($("right"), checkData.problems, checkData.counts, checkNewOnly);
    } else if (playing) {
      const against = previousRevision(); // worked out each time: the view may have changed since Play started
      if (against !== compare.against) compare = { against, rows: null };
      playRun = runPlay(revView ? revView.sheet : sheet, scenario);
      renderPlayPanel($("right"), revView ? revView.sheet : sheet, playRun, scenario.trips || [], compare);
    } else if (revView) {
      const names = Object.fromEntries((revView.removed || []).map((r: any) => [r.uid, r.name]));
      renderRevisionPanel($("right"), data!, current, revView, changeLines(data!, revView.diff, names));
    } else {
      if (refused?.change !== changeKey()) refused = null; // the change moved on: the list may no longer hold
      renderRight($("right"), data!, current, changes, refused?.errors);
    }
  });
  drawSheet(keepView);
  show3d();
  renderChips();
  renderStatus();
}

$("revSeg").addEventListener("click", (e) => {
  const b = (e.target as Element).closest<HTMLElement>("[data-rev-seg]");
  if (b) showRevision(b.dataset.revSeg ? b.dataset.revSeg : null);
});

const LIST_NAMES: Record<keyof Lists, string> = {
  lines: S.lineList, instruments: S.instrumentIndex, valves: S.valveList, ce: S.causeEffect,
};

function renderLists() {
  if (!data) return;
  const sheets = revView ? [revView.sheet] : Object.values(data.sheets);
  const lists = buildLists(sheets, revView ? revView.diff : data.diff, revView ? revView.removed : data.removed || []);
  const list = lists[listKey];
  const rows = changedOnly ? list.rows.filter((r) => r.delta) : list.rows;
  $("lists").innerHTML = `
    <div class="listbar">
      <div class="seg" role="tablist">${(Object.keys(lists) as (keyof Lists)[]).map((k) =>
        `<button role="tab" data-list="${k}" aria-selected="${k === listKey}" aria-pressed="${k === listKey}">${esc(LIST_NAMES[k])} <span class="muted">${lists[k].rows.length}</span>${lists[k].changed ? ` <span class="dcount">Δ${lists[k].changed}</span>` : ""}</button>`).join("")}</div>
      <label class="only"><input type="checkbox" id="changedOnly" ${changedOnly ? "checked" : ""}> ${esc(S.changedOnly)}</label>
    </div>
    ${rows.length ? `<div class="tablewrap"><table class="list" data-testid="list-table"><thead><tr><th class="d">Δ</th>${list.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr data-row="${esc(r.uid)}" data-sheet-name="${esc(r.sheet || "")}" class="${r.delta ? "delta" : ""}${r.delta === "−" ? " gone" : ""}" title="${esc(S.rowHint)}" tabindex="0"><td class="d">${esc(r.delta)}</td>${r.cells.map((c, i) => `<td${i === 0 ? ' class="mono"' : ""}>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
      : `<p class="muted empty">${esc(changedOnly ? S.noChangedRows : S.noRows)}</p>`}`;
}

$("lists").addEventListener("click", (e) => {
  const t = e.target as HTMLElement;
  const lb = t.closest<HTMLElement>("[data-list]");
  if (lb) {
    listKey = lb.dataset.list as keyof Lists;
    return renderLists();
  }
  if (t.id === "changedOnly") {
    changedOnly = (t as HTMLInputElement).checked;
    return renderLists();
  }
  const tr = t.closest<HTMLElement>("[data-row]");
  if (tr) openRow(tr);
});
$("lists").addEventListener("keydown", (e) => {
  const tr = (e.target as HTMLElement).closest<HTMLElement>("[data-row]");
  if (tr && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    openRow(tr);
  }
});

function openRow(tr: HTMLElement) {
  const sheetName = tr.dataset.sheetName;
  const target = Object.entries(data?.sheets || {}).find(([, s]: any) => s.sheet.drawing_number === sheetName)?.[0];
  if (target && target !== current && !revView) {
    current = target;
    selection = [];
  }
  setTab("drawing");
  render();
  requestAnimationFrame(() => requestAnimationFrame(() => locate(tr.dataset.row!)));
}

/** Locate: bring a changed object into view, select it and flash it (Drawing), or turn the camera to it (3D). */
function locate(uid: string) {
  if (asDrawers(innerWidth) && panels.right) {
    panels.right = false; // a floating panel would cover what we just found
    layoutPanels();
  }
  const removed = (revView?.removed || []).some((r: any) => r.uid === uid);
  if (!removed) {
    selection = [uid];
    renderChips();
  }
  if (tab !== "drawing") {
    show3d();
    if (view3d.focus(uid)) return;
  }
  const svg = inner.querySelector("svg");
  const g = svg?.querySelector<SVGGraphicsElement>(`[data-uid="${CSS.escape(uid)}"], [data-ghost="${CSS.escape(uid)}"]`);
  let box: Box | null = null;
  try {
    const bb = g?.getBBox();
    if (bb && bb.width + bb.height > 0) box = { x0: bb.x, y0: bb.y, x1: bb.x + bb.width, y1: bb.y + bb.height };
  } catch { /* not rendered */ }
  if (!box) {
    const item = ((revView?.sheet || data?.sheets[current])?.items || []).find((i: any) => i.uid === uid);
    if (item) box = boxOf(item.position.bbox, sheetSize.w, sheetSize.h);
  }
  if (!box) return toast(S.cannotLocate);
  pz.zoomTo(box);
  inner.querySelectorAll(".sel").forEach((e) => e.classList.remove("sel"));
  if (!removed) g?.classList.add("sel");
  if (g) {
    g.classList.remove("flash");
    void (g as unknown as HTMLElement).getBoundingClientRect();
    g.classList.add("flash");
    setTimeout(() => g.classList.remove("flash"), 1600);
  }
}

const revisionRequests = latestOnly(); // a slow answer for a revision you clicked away from is dropped

async function showRevision(rev: string | null) {
  const sheet = current;
  wanted = rev;
  await revisionRequests(
    async () => {
      if (rev === null) return { ok: true, view: null };
      const r = await fetch(`/api/revision/${encodeURIComponent(sheet)}/${encodeURIComponent(rev)}`).catch(() => null);
      return r && r.ok ? { ok: true, view: await r.json() } : { ok: false, view: null, status: r ? r.status : 0 };
    },
    (res: { ok: boolean; view: any; status?: number }) => {
      viewing = res.ok ? rev : null;
      if (!res.ok) wanted = null;
      revView = res.view;
      if (!res.ok) toast(`${S.rev(rev!)}: HTTP ${res.status}`);
      render(true);
    },
  );
}

$("left").addEventListener("click", (e) => {
  const t = e.target as Element;
  const sheetBtn = t.closest<HTMLElement>("[data-sheet]");
  if (sheetBtn?.dataset.sheet && sheetBtn.dataset.sheet !== current) {
    current = sheetBtn.dataset.sheet;
    selection = [];
    viewing = null;
    wanted = null;
    revView = null;
    render();
    return;
  }
  const revBtn = t.closest<HTMLElement>("[data-rev]");
  if (revBtn?.dataset.rev !== undefined) return void showRevision(revBtn.dataset.rev);
  if (t.closest("[data-focus=changes]")) showRevision(null);
});

$("right").addEventListener("click", async (e) => {
  const target = e.target as HTMLElement;
  if (target.id === "backToCurrent") return void showRevision(null);
  const loc = target.closest<HTMLElement>("[data-locate]");
  if (loc) return void locate(loc.dataset.locate!);
  if (target.id === "export") {
    e.preventDefault();
    const r = await exportDexpi(target.getAttribute("href") || "");
    if (!r.ok) toast(r.message || "");
    else if (r.notes) toast(S.exportNotes(r.notes.split("\n").length));
    return;
  }
});

// Save the changes as the next revision. New errors stop it until they are fixed or a person gives a reason.
$("right").addEventListener("submit", async (e) => {
  if ((e.target as HTMLElement).id !== "saveForm" || !data) return;
  e.preventDefault();
  const missing = [$<HTMLInputElement>("revDesc"), $<HTMLInputElement>("acceptReason")].find((f) => f && !f.value.trim());
  if (missing) {
    missing.focus();
    toast(missing.placeholder);
    return;
  }
  const saving = changeKey();
  const r = await revise($<HTMLInputElement>("revDesc").value.trim(), $<HTMLInputElement>("acceptReason")?.value.trim());
  refused = r.data.new_errors ? { errors: r.data.new_errors, change: saving } : null;
  if (r.ok) {
    lastChange = "";
    chat = initialChat;
    ($("saveForm") as HTMLFormElement | null)?.reset(); // the next revision starts empty; a refused one keeps what was typed
    toast(S.savedAs(r.data.revisions));
  } else if (!refused) toast(r.data.message || `HTTP ${r.status}`);
  await refresh();
  if (refused) $("acceptReason")?.focus();
});

// Record a revision's next step (R7): the name always comes from the person, never from Claude.
$("right").addEventListener("submit", async (e) => {
  const form = (e.target as HTMLElement).closest<HTMLFormElement>("#statusForm");
  if (!form || !data) return;
  e.preventDefault();
  const val = (id: string) => ($<HTMLInputElement>(id)?.value || "").trim();
  const r = await setStatus({
    sheet: data.sheets[current].sheet.drawing_number,
    rev: form.dataset.rev!,
    status: val("stStatus"),
    by: val("stBy"),
    date: val("stDate") || undefined,
    installed_by: val("stInstalledBy") || undefined,
  });
  toast(r.ok ? S.stepRecorded(r.data.rev, r.data.status) : r.data.message || `HTTP ${r.status}`);
  if (r.ok) form.reset(); // the next step starts empty; a failed one keeps what was typed
  await refresh();
});

// ---------- chat ----------
function dispatch(e: ChatEvent) {
  chat = chatReduce(chat, e);
  renderStatus();
}

function renderStatus() {
  const el = $("status");
  el.className = "status" + (chat.status === "error" || chat.status === "busy" ? " error" : "");
  const sendBtn = $<HTMLButtonElement>("send");
  sendBtn.disabled = chat.status === "working";
  askBox.disabled = chat.status === "working";
  if (chat.status === "working") {
    const step = chat.progress[chat.progress.length - 1];
    el.innerHTML = `<span class="work"></span><span>${esc(S.working)}</span>${step ? `<span class="mono muted">${esc(step)}</span>` : ""}`;
  } else if (chat.status === "error" || chat.status === "busy") {
    el.innerHTML = `<span>${esc(chat.status === "busy" ? S.busy : chat.message)}</span>`;
  } else if (data && changeLines(data).length) {
    const msg = lastChange || chat.message;
    el.innerHTML = `<span>${esc(S.lastChange)}: ${esc(msg || changeLines(data).map((c) => `${c.verb} ${c.name}`).join("; "))}</span> · <button id="undo">${esc(S.undo)}</button>`;
  } else {
    el.innerHTML = chat.message ? `<span class="msg">${esc(chat.message)}</span>` : "";
  }
}

$("status").addEventListener("click", async (e) => {
  if ((e.target as Element).id !== "undo") return;
  if (!confirm(S.discardConfirm)) return;
  const r = await undo();
  if (!r.ok) toast(r.data.message || `HTTP ${r.status}`);
  lastChange = "";
  chat = initialChat;
  await refresh();
});

async function send() {
  const text = askBox.value.trim();
  if (!text || chat.status === "working") return;
  if (viewing !== null) await showRevision(null);
  dispatch({ type: "send" });
  await ask(text, selection, {
    progress: (t) => dispatch({ type: "progress", text: t }),
    done: (t) => {
      askBox.value = "";
      lastChange = t.split("\n")[0].slice(0, 160);
      dispatch({ type: "done", text: lastChange });
    },
    error: (m) => dispatch({ type: "error", message: m }),
    conflict: (m) => dispatch({ type: "conflict", message: m }),
  });
  await refresh();
}

$("send").onclick = send;
askBox.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    send();
  }
});
askBox.addEventListener("input", () => {
  askBox.style.height = "auto";
  askBox.style.height = askBox.scrollHeight + "px";
});

// ---------- check ----------
$("checkBtn").addEventListener("click", () => setChecking(!checking));

async function runCheck() {
  const r = await fetch("/api/check").catch(() => null);
  checkData = r && r.ok ? await r.json() : null;
  if (!checkData) toast(`${S.checkTitle}: HTTP ${r ? r.status : 0}`);
  const errors = checkData?.counts.error || 0;
  $("checkBtn").dataset.errors = String(errors);
}

async function setChecking(on: boolean) {
  checking = on;
  if (on && reviewing) stopReviewing();
  if (on && playing) setPlaying(false);
  $("checkBtn").setAttribute("aria-pressed", String(on));
  if (on) {
    if (!panels.right) {
      panels.right = true;
      layoutPanels();
    }
    await runCheck();
  }
  render(true);
}

$("right").addEventListener("click", (e) => {
  const t = e.target as HTMLElement;
  if (checking && t.id === "checkClose") return void setChecking(false);
  if (checking && t.id === "checkNewOnly") {
    checkNewOnly = (t as HTMLInputElement).checked;
    return render(true);
  }
  // a problem (from Check, or one that stopped a save) can be on another sheet: go there before Locate runs
  const loc = t.closest<HTMLElement>("[data-locate-sheet]");
  if (loc) {
    const target = Object.entries(data?.sheets || {}).find(([, s]: any) => s.sheet.drawing_number === loc.dataset.locateSheet)?.[0];
    if (target && target !== current) {
      current = target;
      render();
    }
  }
}, true);

// ---------- review mode ----------
// Go through what Claude read from a scan: confirm or fix items (list or drawing), mark areas reviewed or
// unreadable, add what the read missed. Every change goes through the same operations as `schemantics change`.
let reviewing = false;
let reviewFilter: ReviewFilter = "open";
let reviewCur: string | null = null;
let spaceDown = false;
let drawStart: { x: number; y: number } | null = null;
let drawnBox: number[] | null = null; // the box dragged on the drawing while its menu is open; kept across reloads
let justDrew = false;
const REVIEWER_KEY = "schemantics.reviewer";
const reviewer = () => localStorage.getItem(REVIEWER_KEY) || "";
pz.holdPan = () => reviewing && tab === "drawing" && !spaceDown;
$("reviewBtn").addEventListener("click", () => (reviewing ? stopReviewing() : startReviewing()));

function startReviewing() {
  if (playing) setPlaying(false);
  if (checking) {
    checking = false;
    $("checkBtn").setAttribute("aria-pressed", "false");
  }
  reviewing = true;
  $("reviewBtn").setAttribute("aria-pressed", "true");
  setTab("drawing");
  if (!panels.right) {
    panels.right = true;
    layoutPanels();
  }
  reviewCur = nextToReview(currentReview(), null);
  render();
}

function stopReviewing() {
  reviewing = false;
  closeMenu();
  $("reviewBtn").setAttribute("aria-pressed", "false");
  render(true);
}

const currentReview = (): ReviewItem[] => reviewItems(data?.sheets[current]);
const reviewItem = (uid: string | null) => currentReview().find((i) => i.uid === uid) || null;

function drawReviewMarks(svg: SVGSVGElement, sheet: any, W: number, H: number) {
  const layer = document.createElementNS(SVGNS, "g");
  layer.setAttribute("class", "rv");
  layer.innerHTML = `<defs><pattern id="rvHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
    <rect width="3" height="8" class="rv-hatch"/></pattern></defs>`;
  const rect = (b: number[], cls: string, attrs: Record<string, string> = {}) => {
    const r = document.createElementNS(SVGNS, "rect");
    const x = boxOf(b, W, H);
    r.setAttribute("x", String(x.x0)); r.setAttribute("y", String(x.y0));
    r.setAttribute("width", String(x.x1 - x.x0)); r.setAttribute("height", String(x.y1 - x.y0));
    r.setAttribute("class", cls);
    for (const [k, v] of Object.entries(attrs)) r.setAttribute(k, v);
    layer.appendChild(r);
  };
  for (const a of sheet.review_areas || []) rect(a.bbox, `rv-area ${a.state}`, { "data-testid": "review-area" });
  for (const i of reviewItems(sheet))
    rect(i.bbox, `rv-item ${i.confirmed ? "ok" : "open"}${i.uid === reviewCur ? " cur" : ""}`, { "data-review-item": i.uid, "data-testid": "review-item" });
  if (drawnBox) rect(drawnBox, "rv-drawing");
  svg.appendChild(layer);
}

/** Where a pointer is, in drawing units. */
function drawingPoint(e: { clientX: number; clientY: number }) {
  const r = wrap.getBoundingClientRect();
  return { x: (e.clientX - r.left - pz.x) / pz.k, y: (e.clientY - r.top - pz.y) / pz.k };
}

wrap.addEventListener("pointerdown", (e) => {
  if (!pz.holdPan() || e.button !== 0 || (e.target as Element).closest("#rvMenu")) return;
  drawStart = drawingPoint(e);
});
window.addEventListener("pointermove", (e) => {
  if (!drawStart) return;
  const p = drawingPoint(e);
  let r = inner.querySelector<SVGRectElement>("rect.rv-drawing");
  if (!r) {
    r = document.createElementNS(SVGNS, "rect");
    r.setAttribute("class", "rv-drawing");
    inner.querySelector("svg")?.appendChild(r);
  }
  r.setAttribute("x", String(Math.min(p.x, drawStart.x))); r.setAttribute("y", String(Math.min(p.y, drawStart.y)));
  r.setAttribute("width", String(Math.abs(p.x - drawStart.x))); r.setAttribute("height", String(Math.abs(p.y - drawStart.y)));
});
window.addEventListener("pointerup", (e) => {
  if (!drawStart) return;
  const box = boxFromDrag(drawStart, drawingPoint(e), sheetSize.w, sheetSize.h);
  drawStart = null;
  if (!box) return inner.querySelector("rect.rv-drawing")?.remove();
  justDrew = true;
  drawnBox = box;
  render(true); // draws the box from drawnBox, so a reload can't lose it
  openMenu(box, areaMenu(), (what) => areaAction(what, box));
});

/** A click on the drawing in review mode. Returns true when it was handled here. */
function reviewClick(e: MouseEvent): boolean {
  if (justDrew) {
    justDrew = false;
    return true;
  }
  if ((e.target as Element).closest("#rvMenu")) return true;
  const hit = (e.target as Element).closest<SVGElement>("[data-review-item]");
  if (!hit) {
    closeMenu();
    return false;
  }
  reviewCur = hit.dataset.reviewItem!;
  render(true);
  openItemMenu();
  return true;
}

function openItemMenu() {
  const i = reviewItem(reviewCur);
  const el = i && inner.querySelector<SVGElement>(`[data-review-item="${CSS.escape(i.uid)}"]`);
  if (!i || !el) return;
  openMenu(el, itemMenu(i), async (what) => {
    if (what === "confirm") await confirmItem(i.uid);
    if (what === "fix") openFixMenu();
  });
}

function openFixMenu() {
  const i = reviewItem(reviewCur);
  const el = i && inner.querySelector<SVGElement>(`[data-review-item="${CSS.escape(i.uid)}"]`);
  if (!i || !el) return;
  const save = async () => {
    const by = needReviewer();
    if (!by) return;
    const tag = $<HTMLInputElement>("fixTag").value.trim();
    if (await reviewChange({ op: "fix", ref: i.uid, tag, by })) moveOn(i.uid);
  };
  const menu = openMenu(el, fixMenu(i), (what) => (what === "fix-save" ? save() : undefined));
  const input = menu.querySelector<HTMLInputElement>("#fixTag")!;
  input.focus();
  input.select();
  input.addEventListener("keydown", (k) => { if (k.key === "Enter") save(); });
}

async function areaAction(what: string, box: number[]) {
  if (what === "reviewed" || what === "unreadable") {
    const by = needReviewer();
    if (!by) return;
    const note = $<HTMLInputElement>("areaNote").value.trim();
    await reviewChange({ op: "mark-area", sheet: current, bbox: box, state: what, by, note });
  }
  if (what === "add") showAddMenu("instrument", box);
}

function showAddMenu(kind: string, box: number[]) {
  const lines = (data?.sheets[current]?.lines || []).map((l: any) => l.line_number).filter(Boolean);
  const menu = openMenu(box, addMenu(kind, lines), async (what) => {
    if (what !== "add-save") return;
    const k = $<HTMLSelectElement>("addKind").value;
    const tag = $<HTMLInputElement>("addTag").value.trim();
    const cls = $<HTMLSelectElement>("addClass")?.value;
    const body = k === "valve"
      ? { op: "insert-in-line", line: $<HTMLSelectElement>("addLine")?.value || "", cls, tag, bbox: box }
      : { op: "add-item", sheet: current, kind: k, cls: k === "instrument" ? "ProcessInstrumentationFunction" : cls, tag, bbox: box };
    await reviewChange(body);
  });
  menu.querySelector<HTMLSelectElement>("#addKind")!.addEventListener("change", (e) => showAddMenu((e.target as HTMLSelectElement).value, box));
  menu.querySelector<HTMLInputElement>("#addTag")!.focus();
}

/** A small menu next to `anchor` (an element, or a box on the sheet). `act` gets the data-menu value pressed. */
function openMenu(anchor: Element | number[], html: string, act: (what: string) => unknown): HTMLElement {
  const keepDrawn = Array.isArray(anchor);
  closeMenu(keepDrawn);
  const menu = document.createElement("div");
  menu.id = "rvMenu";
  menu.className = "rvmenu";
  menu.setAttribute("data-testid", "review-menu");
  menu.innerHTML = html;
  const stage = wrap.parentElement!.getBoundingClientRect();
  const a = Array.isArray(anchor) ? sheetBoxOnScreen(anchor) : anchor.getBoundingClientRect();
  menu.style.left = `${Math.min(a.right - stage.left + 10, stage.width - 260)}px`;
  menu.style.top = `${Math.max(8, a.top - stage.top)}px`;
  menu.addEventListener("pointerdown", (e) => e.stopPropagation());
  menu.addEventListener("click", (e) => {
    const b = (e.target as Element).closest<HTMLElement>("[data-menu]");
    if (!b) return;
    if (b.dataset.menu === "close") return closeMenu();
    act(b.dataset.menu!);
  });
  wrap.parentElement!.appendChild(menu);
  return menu;
}

/** Where a box on the sheet (fractions) is on screen right now. */
function sheetBoxOnScreen(b: number[]) {
  const r = wrap.getBoundingClientRect(), x = boxOf(b, sheetSize.w, sheetSize.h);
  return { right: r.left + pz.x + x.x1 * pz.k, top: r.top + pz.y + x.y0 * pz.k };
}

function closeMenu(keepDrawn = false) {
  document.getElementById("rvMenu")?.remove();
  if (keepDrawn) return;
  drawnBox = null;
  inner.querySelector("rect.rv-drawing")?.remove();
}

function needReviewer(): string | null {
  const by = reviewer().trim();
  if (by) return by;
  toast(S.reviewNeedName);
  document.getElementById("reviewBy")?.focus();
  return null;
}

async function reviewChange(body: Record<string, unknown>): Promise<boolean> {
  const r = await change(body);
  toast(r.data.message || (r.ok ? "" : `HTTP ${r.status}`));
  if (!r.ok) return false;
  closeMenu();
  await refresh();
  return true;
}


async function confirmItem(uid: string) {
  const by = needReviewer();
  if (by && (await reviewChange({ op: "confirm", refs: [uid], by }))) moveOn(uid);
}

/** After confirming, go to the next item still to confirm. */
function moveOn(from: string) {
  reviewCur = nextToReview(currentReview(), from);
  render(true);
  focusReviewItem();
}

function focusReviewItem() {
  const i = reviewItem(reviewCur);
  if (i) pz.zoomTo(boxOf(i.bbox, sheetSize.w, sheetSize.h));
}

$("right").addEventListener("input", (e) => {
  if ((e.target as HTMLElement).id === "reviewBy") localStorage.setItem(REVIEWER_KEY, (e.target as HTMLInputElement).value);
});
$("right").addEventListener("submit", (e) => {
  if ((e.target as HTMLElement).id === "reviewByForm") e.preventDefault();
});
$("right").addEventListener("click", async (e) => {
  if (!reviewing) return;
  const t = e.target as HTMLElement;
  if (t.id === "reviewClose") return stopReviewing();
  const f = t.closest<HTMLElement>("[data-review-filter]");
  if (f) {
    reviewFilter = f.dataset.reviewFilter as ReviewFilter;
    return render(true);
  }
  const c = t.closest<HTMLElement>("[data-review-confirm]");
  if (c) return confirmItem(c.dataset.reviewConfirm!);
  const u = t.closest<HTMLElement>("[data-review-unmark]");
  if (u) return void reviewChange({ op: "unmark-area", uid: u.dataset.reviewUnmark });
  const a = t.closest<HTMLElement>("[data-review-area]");
  if (a) {
    const area = (data?.sheets[current]?.review_areas || []).find((x: any) => x.uid === a.dataset.reviewArea);
    if (area) pz.zoomTo(boxOf(area.bbox, sheetSize.w, sheetSize.h));
    return;
  }
  const row = t.closest<HTMLElement>("[data-review-row]");
  if (row) {
    closeMenu();
    reviewCur = row.dataset.reviewRow!;
    render(true);
    focusReviewItem();
  }
});

document.addEventListener("keydown", (e) => {
  if (!reviewing || tab !== "drawing") return;
  const typing = (e.target as HTMLElement).closest("input, textarea, select");
  if (e.key === "Escape") return closeMenu();
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === " ") {
    e.preventDefault();
    spaceDown = true;
    wrap.classList.add("panning");
    return;
  }
  const list = reviewFilter === "open" ? currentReview().filter((i) => !i.confirmed || i.uid === reviewCur) : currentReview();
  const at = list.findIndex((i) => i.uid === reviewCur);
  if (e.key === "j" || e.key === "k") {
    const next = list[Math.max(0, Math.min(list.length - 1, at + (e.key === "j" ? 1 : -1)))];
    if (!next) return;
    closeMenu();
    reviewCur = next.uid;
    render(true);
    focusReviewItem();
  } else if (e.key === "c" && reviewCur) {
    closeMenu();
    confirmItem(reviewCur);
  } else if (e.key === "f" && reviewCur) {
    e.preventDefault();
    openFixMenu();
  }
});
document.addEventListener("keyup", (e) => {
  if (e.key === " ") {
    spaceDown = false;
    wrap.classList.remove("panning");
  }
});

// ---------- play mode ----------
$("playBtn").addEventListener("click", () => setPlaying(!playing));

function setPlaying(on: boolean) {
  playing = on;
  if (on && reviewing) stopReviewing();
  if (on && checking) {
    checking = false;
    $("checkBtn").setAttribute("aria-pressed", "false");
  }
  playRun = null;
  compare = { against: previousRevision(), rows: null };
  $("playBtn").textContent = playing ? S.stop : S.play;
  $("playBtn").setAttribute("aria-pressed", String(playing));
  if (playing && !panels.right) {
    panels.right = true; // the scenario lives in the right panel
    layoutPanels();
  }
  render(true);
}

/** The revision this view is compared against: the last saved one for Now, the one before for an earlier revision. */
function previousRevision(): string | null {
  const revs = (data?.sheets[current]?.sheet?.revisions || []).map((r: any) => String(r.rev));
  if (!revs.length) return null;
  if (!revView) return revs[revs.length - 1];
  const i = revs.indexOf(String(revView.rev));
  return i > 0 ? revs[i - 1] : null;
}

function toggleValve(uid: string) {
  const item = (revView ? revView.sheet : data?.sheets[current])?.items.find((i: any) => i.uid === uid);
  const key = item?.tag || uid;
  const now = playRun?.valves.get(uid)?.open ?? true;
  scenario = { ...scenario, valves: { ...scenario.valves, [key]: !now } };
  compare = { ...compare, rows: null };
  render(true);
}

$("right").addEventListener("click", async (e) => {
  if (!playing) return;
  const t = e.target as HTMLElement;
  const valve = t.closest<HTMLElement>("[data-valve]");
  if (valve) {
    scenario = { ...scenario, valves: { ...scenario.valves, [valve.dataset.valve!]: valve.dataset.open !== "true" } };
    compare = { ...compare, rows: null };
    return render(true);
  }
  const trip = t.closest<HTMLElement>("[data-trip]");
  if (trip) {
    const tag = trip.dataset.trip!;
    const on = scenario.trips || [];
    scenario = { ...scenario, trips: on.includes(tag) ? on.filter((x) => x !== tag) : [...on, tag] };
    compare = { ...compare, rows: null };
    return render(true);
  }
  if (t.id === "playReset") {
    scenario = { valves: {}, trips: [] };
    compare = { ...compare, rows: null };
    return render(true);
  }
  if (t.id === "playStop") return setPlaying(false);
  if (t.id === "playCompare" && compare.against !== null && playRun) {
    const r = await fetch(`/api/revision/${encodeURIComponent(current)}/${encodeURIComponent(compare.against)}`).catch(() => null);
    if (!r || !r.ok) return toast(`${S.rev(compare.against)}: HTTP ${r ? r.status : 0}`);
    const older = (await r.json()).sheet;
    compare = { ...compare, rows: compareRuns(runPlay(older, scenario), playRun) };
    return render(true);
  }
});

// ---------- import ----------
let pendingFile: File | null = null;
$("importTitle").textContent = S.importTitle;
($("unitLabel").firstElementChild as HTMLElement).textContent = S.unit;
($("drawingLabel").firstElementChild as HTMLElement).textContent = S.drawingNo;
$<HTMLInputElement>("importDrawing").placeholder = S.fromFile;
$("importCancel").textContent = S.cancel;

document.addEventListener("click", (e) => {
  if ((e.target as Element).closest("[data-import]")) $<HTMLInputElement>("fileInput").click();
});
$<HTMLInputElement>("fileInput").addEventListener("change", (e) => {
  const input = e.target as HTMLInputElement;
  if (input.files?.[0]) openImport(input.files[0]);
  input.value = "";
});

function openImport(file: File) {
  pendingFile = file;
  const kind = importKind(file.name);
  const units: string[] = (data?.index?.units || []).map((u: any) => u.name || u.id);
  $("unitList").innerHTML = units.map((u) => `<option value="${esc(u)}"></option>`).join("");
  const unit = $<HTMLInputElement>("importUnit");
  if (!unit.value) unit.value = units[0] || "area-1";
  $<HTMLInputElement>("importDrawing").value = "";
  $("importFile").textContent = file.name;
  $("importNote").textContent = kind === "dexpi" ? S.importDexpiNote : kind === "scan" ? S.importScanNote : S.importUnsupported;
  $("drawingLabel").hidden = kind !== "dexpi";
  $("unitLabel").hidden = kind === "unsupported";
  $("importGo").hidden = kind === "unsupported";
  $("importGo").textContent = kind === "scan" ? S.askClaude : S.importGo;
  $("importError").textContent = "";
  $("importDlg").hidden = false;
  (kind === "unsupported" ? $("importCancel") : unit).focus();
}

function closeImport() {
  $("importDlg").hidden = true;
  pendingFile = null;
}
$("importCancel").onclick = closeImport;
$("importDlg").addEventListener("keydown", (e) => { if (e.key === "Escape") closeImport(); });

$("importForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!pendingFile) return;
  const unit = $<HTMLInputElement>("importUnit").value.trim();
  if (!unit) return void ($("importError").textContent = S.unit);
  const go = $<HTMLButtonElement>("importGo");
  go.disabled = true;
  go.textContent = S.importing;
  try {
    if (importKind(pendingFile.name) === "scan") {
      const r = await saveToInbox(pendingFile);
      if (!r.ok) return void ($("importError").textContent = r.data.message);
      closeImport();
      askBox.value = S.scanRequest(r.data.path, unit);
      askBox.focus();
      return;
    }
    const r = await importDexpi(pendingFile, unit, $<HTMLInputElement>("importDrawing").value.trim());
    if (!r.ok) return void ($("importError").textContent = r.data.message);
    closeImport();
    toast(S.imported(r.data.drawing));
    await refresh();
    if (data?.sheets[r.data.sheet_uid]) {
      current = r.data.sheet_uid;
      viewing = null;
      wanted = null;
      revView = null;
      setTab(DEFAULT_TAB);
      render();
    }
  } finally {
    go.disabled = false;
    go.textContent = importKind(pendingFile?.name || "") === "scan" ? S.askClaude : S.importGo;
  }
});

// drop a file anywhere on the viewer
let dragDepth = 0;
const hasFiles = (e: DragEvent) => !!e.dataTransfer && [...e.dataTransfer.types].includes("Files");
document.addEventListener("dragenter", (e) => {
  if (!hasFiles(e)) return;
  dragDepth++;
  $("dropZone").textContent = S.dropHere;
  $("dropZone").hidden = false;
});
document.addEventListener("dragleave", (e) => {
  if (!hasFiles(e)) return;
  if (--dragDepth <= 0) $("dropZone").hidden = true;
});
document.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
document.addEventListener("drop", (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  dragDepth = 0;
  $("dropZone").hidden = true;
  const f = e.dataTransfer!.files[0];
  if (f) openImport(f);
});

// ---------- data ----------
const plantRequests = latestOnly(); // a reload started mid-save must not overwrite the reload after it
let lastRefresh: Promise<void> = Promise.resolve();
/** Reload the plant. Resolves once the newest reload has been applied, so a caller (save, import) always sees
 * the latest data even when its own answer was dropped as stale. */
async function refresh(): Promise<void> {
  let p = loadPlant();
  lastRefresh = p;
  await p;
  while (lastRefresh !== p) {
    p = lastRefresh;
    await p;
  }
}
async function loadPlant(): Promise<void> {
  try {
    if (!(await plantRequests(getPlant, (d) => (data = d)))) return;
  } catch (e) {
    dispatch({ type: "error", message: String(e) });
    return;
  }
  if (checking) await runCheck();
  // reload what the person asked for last, not what finished loading last (a click may still be in flight)
  if (wanted !== null) return showRevision(wanted);
  render(true);
}

render();
if (!data) refresh();
onPlantChanged(() => refresh());
window.addEventListener("resize", () => pz.fit());
