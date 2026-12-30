import { expect, test, type Page } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, utimesSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = resolve(fileURLToPath(new URL("../..", import.meta.url)));  // viewer/e2e -> repo
const BIN = join(REPO, "bin/schemantics");
let server: ChildProcess;
let url = "";
let root = "";

test.beforeAll(async () => {
  root = join(mkdtempSync(join(tmpdir(), "schemantics-e2e-")), "plant");
  execFileSync(BIN, ["init", "E2E plant", "--root", root]);
  execFileSync(BIN, ["import-dexpi", join(REPO, "examples/dexpi-reference-pid.xml"), "--unit", "area-47", "--root", root]);
  const agent = JSON.stringify(["python3", join(REPO, "tests/e2e/stub_agent.py")]);
  server = spawn(BIN, ["view", "--root", root, "--no-browser", "--agent", agent], { stdio: ["ignore", "pipe", "inherit"] });
  url = await new Promise<string>((ok, fail) => {
    server.stdout!.on("data", (b: Buffer) => {
      const m = /Open: (\S+)/.exec(b.toString());
      if (m) ok(m[1]);
    });
    server.on("exit", () => fail(new Error("server exited")));
  });
});

test.afterAll(() => server?.kill());

async function ask(page: Page, text: string) {
  await page.getByPlaceholder("Describe a change, or ask about the plant").fill(text);
  await page.getByRole("button", { name: "Send to Claude" }).click();
}

test("change, undo, redo, save as revision, export", async ({ page }) => {
  await page.goto(url);
  // a plant opens in Topology
  await expect(page.getByTestId("view3d")).toBeVisible();
  await expect(page.getByRole("button", { name: "Topology" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Drawing", exact: true }).click();
  await expect(page.getByTestId("sheet-svg")).toBeVisible();
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 0");


  // the mouse reaches the drawing and the 3D view: wheel zooms, drag rotates
  const stageBox = (await page.locator(".stage").boundingBox())!;
  const mid = { x: stageBox.x + stageBox.width / 2, y: stageBox.y + stageBox.height / 2 };
  const zoomBefore = await page.locator("#inner").evaluate((e) => (e as HTMLElement).style.transform);
  await page.mouse.move(mid.x, mid.y);
  await page.mouse.wheel(0, -400);
  await expect.poll(() => page.locator("#inner").evaluate((e) => (e as HTMLElement).style.transform)).not.toBe(zoomBefore);
  await page.getByRole("button", { name: "Plant 3D" }).click();
  const topIsCanvas = () => page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.tagName, [mid.x, mid.y]);
  await expect.poll(topIsCanvas).toBe("CANVAS");
  // a plain drag moves around (pans), like a map
  const target = () => page.getByTestId("view3d").getAttribute("data-target");
  const before3d = await target();
  await page.mouse.move(mid.x, mid.y);
  await page.mouse.down();
  await page.mouse.move(mid.x + 120, mid.y + 60, { steps: 8 });
  await page.mouse.up();
  await expect.poll(target).not.toBe(before3d);
  await page.getByRole("button", { name: "Drawing", exact: true }).click();

  // side panels hide and show; the drawing takes the space
  const stage = page.locator(".stage");
  const before = (await stage.boundingBox())!.width;
  await page.getByRole("button", { name: "Hide changes and sheets" }).click();
  await page.getByRole("button", { name: "Hide details panel" }).click();
  await expect(page.locator("#left")).toBeHidden();
  await expect(page.locator("#right")).toBeHidden();
  await expect.poll(async () => (await stage.boundingBox())!.width).toBeGreaterThan(before + 400);
  await page.reload();
  await expect(page.locator("#left")).toBeHidden(); // remembered
  await page.getByRole("button", { name: "Show changes and sheets" }).click();
  await page.getByRole("button", { name: "Show details panel" }).click();
  await expect(page.locator("#left")).toBeVisible();
  await expect(page.locator("#right")).toBeVisible();

  await ask(page, "insert a ball valve V-120 after HV4750.01");
  await expect(page.getByText("Claude is working…")).toBeVisible();
  await expect(page.getByTestId("revision-mark")).toHaveCount(1, { timeout: 30_000 });
  await expect(page.getByTestId("changes")).toContainText("V-120");
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 1 (unsaved)");

  // Check: lint the drawing; the inserted valve's note is new
  await page.getByTestId("check").click();
  await expect(page.getByTestId("check-summary")).toContainText("0 errors");
  await page.locator("details summary").click();
  const note = page.getByTestId("problem").filter({ hasText: "V-120" });
  await expect(note.locator(".newbadge")).toBeVisible();
  await page.getByRole("button", { name: "Close check" }).click();
  await expect(page.getByTestId("check-summary")).toHaveCount(0);

  // the same change in 3D
  await page.getByRole("button", { name: "Plant 3D" }).click();
  const v3 = page.getByTestId("view3d");
  await expect(page.getByTestId("three-canvas")).toBeVisible();
  await expect(page.getByText("Illustrative shapes at drawing positions")).toBeVisible();
  await expect(v3).toHaveAttribute("data-changed", "1");
  expect(Number(await v3.getAttribute("data-objects"))).toBeGreaterThan(20);
  await page.getByRole("button", { name: "Topology" }).click();
  await expect(v3).toHaveAttribute("data-changed", "1");
  await expect(page.getByText("Illustrative shapes at drawing positions")).toBeHidden();
  await page.getByRole("button", { name: "Drawing", exact: true }).click();
  await expect(page.getByTestId("sheet-svg")).toBeVisible();

  // the four lists, with the change marked
  await page.getByRole("button", { name: "Lists", exact: true }).click();
  await page.getByRole("tab", { name: /Valve list/ }).click();
  const v120 = page.locator("[data-testid=list-table] tr", { hasText: "V-120" });
  await expect(v120).toHaveClass(/delta/);
  await expect(v120.locator("td").first()).toHaveText("+");
  await page.getByLabel("Changed only").check();
  await expect(page.locator("[data-testid=list-table] tbody tr")).toHaveCount(1);
  for (const name of [/Line list/, /Instrument index/, /Cause and effect/]) {
    await page.getByRole("tab", { name }).click();
    await expect(page.getByTestId("lists")).toBeVisible();
  }
  await page.getByRole("tab", { name: /Valve list/ }).click();
  await page.locator("[data-testid=list-table] tr", { hasText: "V-120" }).click();
  await expect(page.getByTestId("sheet-svg")).toBeVisible();
  await expect(page.locator("#inner g.sel")).toHaveCount(1);
  await expect(page.locator(".chips")).toContainText("V-120");

  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Discard unsaved changes" }).click();
  await expect(page.getByTestId("revision-mark")).toHaveCount(0);
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 0");

  await ask(page, "insert a ball valve V-120 after HV4750.01");
  await expect(page.getByTestId("revision-mark")).toHaveCount(1, { timeout: 30_000 });
  await page.getByPlaceholder("What is this revision for?").fill("Add isolation valve V-120");
  await page.getByRole("button", { name: "Save as revision" }).click();
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 1");
  await expect(page.getByTestId("revision-mark")).toHaveCount(0);

  // click a revision: see what it changed
  await page.locator("[data-rev='1']").click();
  await expect(page.getByTestId("rev-pill")).toHaveText("Viewing Rev 1");
  await expect(page.getByTestId("revision-mark")).toHaveCount(1);
  await expect(page.getByTestId("changes")).toContainText("V-120");
  // Locate: zoom to the changed item and select it
  const zoomed = await page.locator("#inner").evaluate((e) => (e as HTMLElement).style.transform);
  await page.getByRole("button", { name: "Locate V-120" }).click();
  await expect.poll(() => page.locator("#inner").evaluate((e) => (e as HTMLElement).style.transform)).not.toBe(zoomed);
  await expect(page.locator("#inner g.sel")).toHaveCount(1);
  await expect(page.locator(".chips")).toContainText("V-120");

  // record the revision's next step with a name (R7)
  await page.locator("#stBy").fill("J. Kim");
  // a reload that lands while the name is typed (here: the plant file changes) must not wipe it
  const redrawn = page.waitForResponse((r) => /\/api\/revision\/[^/]+\/1$/.test(r.url()));
  const touched = new Date(Date.now() + 1000);
  utimesSync(join(root, "plant.yaml"), touched, touched);
  await redrawn;
  await page.waitForTimeout(200); // let the redraw run
  await expect(page.locator("#stBy")).toHaveValue("J. Kim");
  await page.getByRole("button", { name: "Record step" }).click();
  await expect(page.getByTestId("status-card")).toContainText("approved by J. Kim");
  await expect(page.locator("#stBy")).toHaveValue(""); // the next step starts empty

  // narrow screen: open panels float over the drawing; Locate closes them to show the item
  await page.setViewportSize({ width: 360, height: 800 });
  const showRight = page.getByRole("button", { name: "Show details panel" });
  if (await showRight.count()) await showRight.click();
  await expect(page.locator("#right")).toBeVisible();
  await expect.poll(async () => (await page.locator(".stage").boundingBox())!.width).toBeGreaterThan(300);
  await page.getByRole("button", { name: "Locate V-120" }).click();
  await expect(page.locator("#right")).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Show details panel" }).click();
  // the plant changes on disk while Rev 0 is still loading: the reload must not put Rev 1 back
  await page.route(/\/api\/revision\/[^/]+\/0$/, async (r) => {
    await new Promise((ok) => setTimeout(ok, 1500));
    await r.continue();
  });
  const reloaded = page.waitForRequest((r) => r.url().endsWith("/api/plant"));
  await page.locator("[data-rev='0']").click();
  const later = new Date(Date.now() + 2000);
  utimesSync(join(root, "plant.yaml"), later, later);
  await reloaded;
  await expect(page.getByTestId("rev-pill")).toHaveText("Viewing Rev 0");
  await page.waitForTimeout(500);
  await expect(page.getByTestId("rev-pill")).toHaveText("Viewing Rev 0");
  await page.unroute(/\/api\/revision\/[^/]+\/0$/);
  await expect(page.getByTestId("revision-mark")).toHaveCount(0);
  await expect(page.getByText("First revision")).toBeVisible();
  // Play mode on Rev 1: close V-120, see the effect, compare with Rev 0
  await page.locator("[data-rev='1']").first().click();
  await expect(page.getByTestId("rev-pill")).toHaveText("Viewing Rev 1");
  await page.getByTestId("play").click();
  await expect(page.getByTestId("play-summary")).toBeVisible();
  await expect(page.getByTestId("play-valves")).toContainText("V-120");
  await page.getByRole("button", { name: "Close V-120" }).click();
  await expect(page.getByRole("button", { name: "Open V-120" })).toBeVisible();
  await expect(page.locator("#inner svg.playing g.shut")).toHaveCount(1);
  await expect(page.getByTestId("play-summary")).toContainText("Flow stops part-way on");
  await page.getByRole("button", { name: "Run the same on Rev 0" }).click();
  await expect(page.getByTestId("play-compare")).toContainText("47123");
  await page.getByRole("button", { name: "Stop playing" }).click();
  await expect(page.getByTestId("play-summary")).toHaveCount(0);
  await page.getByRole("button", { name: "Back to current drawing" }).click();
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 1");

  const download = page.waitForEvent("download");
  await page.getByText("Export DEXPI").click();
  const file = join(root, "..", "export.xml");
  await (await download).saveAs(file);
  execFileSync("uv", ["run", "--quiet", "--project", REPO, "python", "-c",
    "import sys; from schemantics._vendor.pidkg.validate import validate_bytes as v; " +
    "r = v(open(sys.argv[1], 'rb').read()); sys.exit(0 if r.ok else 1)", file]);

  // import a second drawing from the viewer
  const example = join(REPO, "examples", "dexpi-reference-pid.xml");
  await page.getByRole("button", { name: "+ Import drawing" }).click();
  await page.setInputFiles("#fileInput", example);
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByLabel("Drawing number").fill("PID-200");
  await page.getByRole("button", { name: "Import as Rev 0" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(page.locator("#left [data-sheet]")).toHaveCount(2);
  await expect(page.getByTestId("rev-pill")).toHaveText("Rev 0");
  await expect(page.locator(".crumb")).toContainText("PID-200");
  // the same drawing again is refused, nothing written
  await page.setInputFiles("#fileInput", example);
  await page.getByLabel("Drawing number").fill("PID-200");
  await page.getByRole("button", { name: "Import as Rev 0" }).click();
  await expect(page.locator("#importError")).toContainText("already in this plant");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.locator("#left [data-sheet]")).toHaveCount(2);
  // a PDF goes to Claude: saved to the inbox, request waiting in the chat box
  await page.setInputFiles("#fileInput", { name: "sheet 3.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4") });
  await page.getByRole("button", { name: "Ask Claude to import" }).click();
  await expect(page.getByPlaceholder("Describe a change, or ask about the plant")).toHaveValue(/inbox\/sheet 3\.pdf/);
});

test("a save with new errors asks for a reason in the side panel", async ({ page }) => {
  const plant = join(mkdtempSync(join(tmpdir(), "schemantics-e2e-")), "plant");
  const cli = (...args: string[]) => execFileSync(BIN, [...args, "--root", plant]);
  cli("init", "Guardrail plant");
  cli("import-dexpi", join(REPO, "examples/dexpi-reference-pid.xml"), "--unit", "area-47");
  cli("change", "add-signal", "--from", "P4711", "--to", "HV4750.01", "--type", "electrical", "--purpose", "trip");
  cli("revise", "Add the trip");
  cli("change", "remove", "HV4750.01");
  const view = spawn(BIN, ["view", "--root", plant, "--no-browser"], { stdio: ["ignore", "pipe", "inherit"] });
  try {
    const address = await new Promise<string>((ok, fail) => {
      view.stdout!.on("data", (b: Buffer) => {
        const m = /Open: (\S+)/.exec(b.toString());
        if (m) ok(m[1]);
      });
      view.on("exit", () => fail(new Error("server exited")));
    });
    await page.goto(address);
    await page.getByRole("button", { name: "Drawing", exact: true }).click();
    const description = page.getByPlaceholder("What is this revision for?");
    await description.fill("Remove the valve");
    await page.getByRole("button", { name: "Save as revision" }).click();

    // refused: the errors and a reason box, next to the drawing, with the description still there
    const errors = page.getByTestId("new-errors");
    await expect(errors.locator("li")).toHaveCount(2);
    await expect(page.getByTestId("sheet-svg")).toBeVisible();
    await expect(page.locator("#acceptReason")).toBeFocused();
    await expect(description).toHaveValue("Remove the valve");
    await expect(page.getByTestId("rev-pill")).toHaveText("Rev 2 (unsaved)");

    // an empty reason is not a reason
    await page.getByRole("button", { name: "Save with this reason" }).click();
    await expect(errors).toBeVisible();
    await expect(page.getByTestId("rev-pill")).toHaveText("Rev 2 (unsaved)");

    // a reload keeps what was typed
    await page.locator("#acceptReason").fill("The new valve comes next week");
    const redrawn = page.waitForResponse((r) => r.url().endsWith("/api/plant"));
    const touched = new Date(Date.now() + 1000);
    utimesSync(join(plant, "plant.yaml"), touched, touched);
    await redrawn;
    await page.waitForTimeout(200);
    await expect(page.locator("#acceptReason")).toHaveValue("The new valve comes next week");

    // the change itself moves on: the old list no longer holds, so the reason is asked again
    cli("change", "set-attribute", "P4711", "tag", "P4711A");
    await expect(errors).toHaveCount(0);
    await expect(description).toHaveValue("Remove the valve");
    await page.getByRole("button", { name: "Save as revision" }).click();
    await expect(errors.locator("li")).toHaveCount(2);

    await page.locator("#acceptReason").fill("The new valve comes next week");
    await page.getByRole("button", { name: "Save with this reason" }).click();
    await expect(page.getByTestId("rev-pill")).toHaveText("Rev 2");
    await expect(errors).toHaveCount(0);
    await expect(page.locator("#right table")).toContainText("Saved with 2 new errors accepted: The new valve comes next week");
    await page.locator("[data-rev='2']").click();
    await expect(page.getByTestId("accepted-errors")).toContainText("The new valve comes next week");

    // a removed signal is a change of its own: it is named, listed and can be saved
    await page.getByRole("button", { name: "Back to current drawing" }).click();
    const index = JSON.parse(execFileSync("uv", ["run", "--quiet", "--project", REPO, "python", "-c",
      "import json, sys; from pathlib import Path; from schemantics.model.plant import Plant; " +
      "print(json.dumps([s['uid'] for x in Plant.load(Path(sys.argv[1])).sheets.values() for s in x['signals']]))", plant]).toString());
    cli("change", "remove", index[0]);
    await expect(page.getByTestId("changes").locator("li")).toHaveCount(1);
    await expect(page.getByTestId("changes")).toContainText(/Removed\s*Signal .+ → .+/);
    await expect(page.getByRole("button", { name: "Save as revision" })).toBeEnabled();
  } finally {
    view.kill();
  }
});
