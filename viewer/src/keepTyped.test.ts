import { describe, expect, it } from "vitest";
import { keepTyped } from "./keepTyped";

const form = (rev: string, options = ["approved", "issued-for-construction"]) =>
  `<form id="statusForm" data-rev="${rev}"><select id="stStatus">${options.map((o) => `<option>${o}</option>`).join("")}</select>` +
  `<input id="stBy" required><input id="stDate" type="date"></form>`;
const val = (el: HTMLElement, id: string) => el.querySelector<HTMLInputElement>(`#${id}`)!.value;

describe("keepTyped: a panel redrawn while someone is typing keeps what they typed", () => {
  it("keeps a typed name and the chosen step when the same form is drawn again", () => {
    const el = document.createElement("div");
    document.body.append(el);
    el.innerHTML = form("1");
    el.querySelector<HTMLInputElement>("#stBy")!.value = "J. Kim";
    el.querySelector<HTMLSelectElement>("#stStatus")!.value = "issued-for-construction";
    el.querySelector<HTMLInputElement>("#stBy")!.focus();
    keepTyped(el, () => (el.innerHTML = form("1")));
    expect(val(el, "stBy")).toBe("J. Kim");
    expect(val(el, "stStatus")).toBe("issued-for-construction");
    expect(document.activeElement?.id).toBe("stBy");
  });

  it("doesn't carry a name over to another revision's form", () => {
    const el = document.createElement("div");
    el.innerHTML = form("1");
    el.querySelector<HTMLInputElement>("#stBy")!.value = "J. Kim";
    keepTyped(el, () => (el.innerHTML = form("2")));
    expect(val(el, "stBy")).toBe("");
  });

  it("leaves a choice alone when the redrawn list no longer offers it", () => {
    const el = document.createElement("div");
    el.innerHTML = form("1");
    el.querySelector<HTMLSelectElement>("#stStatus")!.value = "approved";
    keepTyped(el, () => (el.innerHTML = form("1", ["issued-for-construction", "as-built"])));
    expect(val(el, "stStatus")).toBe("issued-for-construction");
  });
});
