// Side panels: open or closed, remembered per browser.
export type Panels = { left: boolean; right: boolean };

export function panelDefaults(width: number): Panels {
  return { left: width >= 900, right: width >= 680 };
}

/** Below this width open panels float over the drawing (drawers) instead of taking columns. */
export function asDrawers(width: number): boolean {
  return width < 680;
}

export function gridColumns(p: Panels, width: number): string {
  if (asDrawers(width)) return "0 minmax(0,1fr) 0";
  const [l, r] = width < 1100 ? ["200px", "270px"] : ["236px", "320px"];
  return `${p.left ? l : "0"} minmax(0,1fr) ${p.right ? r : "0"}`;
}

const KEY = "schemantics.panels";

export function loadPanels(width: number): Panels {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "null");
    if (saved && typeof saved.left === "boolean" && typeof saved.right === "boolean") return saved;
  } catch {
    /* storage blocked or unreadable: use defaults */
  }
  return panelDefaults(width);
}

export function savePanels(p: Panels): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(p));
  } catch {
    /* storage blocked: the choice lasts for this page only */
  }
}
