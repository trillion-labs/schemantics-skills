// The panels are redrawn from scratch whenever the plant reloads (a save, a file change, Check).
// keepTyped carries over what someone had typed into a form, and where their cursor was, so a reload
// mid-typing doesn't wipe it.

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** Where a field belongs: its form's id and revision, so a value never moves to another revision's form. */
const keyOf = (f: Field) => `${f.form?.id ?? ""}|${f.form?.dataset.rev ?? ""}|${f.id}`;

export function keepTyped(el: HTMLElement, redraw: () => void): void {
  const typed = new Map<string, string>();
  for (const f of el.querySelectorAll<Field>("form [id]:is(input, select, textarea)")) typed.set(keyOf(f), f.value);
  const focused = el.contains(document.activeElement) ? (document.activeElement as Field) : null;
  const focusKey = focused?.id ? keyOf(focused) : null;
  redraw();
  for (const f of el.querySelectorAll<Field>("form [id]:is(input, select, textarea)")) {
    const v = typed.get(keyOf(f));
    if (v === undefined) continue;
    if (f instanceof HTMLSelectElement && ![...f.options].some((o) => o.value === v)) continue;
    f.value = v;
    if (keyOf(f) === focusKey) f.focus();
  }
}
