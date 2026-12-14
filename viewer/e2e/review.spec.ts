import { expect, test } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

// Review mode on a drawing read from a scan: confirm from the list and from the drawing, fix a tag, mark an area.
const REPO = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const BIN = join(REPO, "bin/schemantics");
let server: ChildProcess;
let url = "";
let root = "";

const sheetFile = () => execFileSync("sh", ["-c", `ls ${root}/units/*/*.plant.yaml`]).toString().trim();

test.beforeEach(async () => {
  root = join(mkdtempSync(join(tmpdir(), "schemantics-review-")), "plant");
  execFileSync(BIN, ["init", "Review plant", "--root", root]);
  execFileSync(BIN, ["import-dexpi", join(REPO, "examples/dexpi-reference-pid.xml"), "--unit", "area-47", "--root", root]);
  // pretend every item was read from a scan, so there is something to confirm
  const mark = `import yaml,sys,glob
p=glob.glob(sys.argv[1]+"/units/*/*.plant.yaml")[0]; s=yaml.safe_load(open(p))
for k,i in enumerate(s["items"]): i["provenance"]={"source":"claude-vision","confidence":round(0.5+0.4*k/len(s["items"]),2)}
open(p,"w").write(yaml.safe_dump(s,sort_keys=False,allow_unicode=True))`;
  execFileSync("uv", ["run", "--frozen", "--project", REPO, "python", "-c", mark, root]);
  server = spawn(BIN, ["view", "--root", root, "--no-browser"], { stdio: ["ignore", "pipe", "inherit"] });
  url = await new Promise<string>((ok, fail) => {
    server.stdout!.on("data", (b: Buffer) => {
      const m = /Open: (\S+)/.exec(b.toString());
      if (m) ok(m[1]);
    });
    server.on("exit", () => fail(new Error("server exited")));
  });
});

test.afterEach(() => server?.kill());

test("review a drawing read from a scan", async ({ page }) => {
  await page.goto(url);
  await page.getByTestId("review").click();
  await expect(page.getByTestId("sheet-svg")).toBeVisible();
  const progress = page.getByTestId("review-progress");
  const total = await page.getByTestId("review-row").count();
  expect(total).toBeGreaterThan(3);
  await expect(progress).toContainText(`0 of ${total} items confirmed`);

  // confirming needs a name
  await page.getByTestId("review-row").first().getByRole("button", { name: "Confirm" }).click();
  await expect(page.locator("#toast")).toContainText("Enter your name");
  await page.getByLabel("Your name").fill("J. Kim");

  // confirm from the list
  await page.getByTestId("review-row").first().getByRole("button", { name: "Confirm" }).click();
  await expect(progress).toContainText(`1 of ${total} items confirmed`);
  expect(readFileSync(sheetFile(), "utf8")).toContain("reviewed_by: J. Kim");

  // confirm from the drawing: click an outlined item, then Confirm in its menu
  await page.locator("[data-review-item].open").first().click({ force: true });
  await page.getByTestId("review-menu").getByRole("button", { name: "Confirm" }).click();
  await expect(progress).toContainText(`2 of ${total} items confirmed`);

  // fix the current item's tag with F
  await page.keyboard.press("f");
  await page.getByTestId("review-menu").getByLabel("Tag").fill("XX-999");
  await page.getByTestId("review-menu").getByRole("button", { name: "Save and confirm" }).click();
  await expect(progress).toContainText(`3 of ${total} items confirmed`);
  expect(readFileSync(sheetFile(), "utf8")).toContain("tag: XX-999");

  // drag a box on the drawing and mark it reviewed
  await page.locator("#fit").click();
  const stage = (await page.locator(".stage").boundingBox())!;
  await page.mouse.move(stage.x + stage.width * 0.3, stage.y + stage.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(stage.x + stage.width * 0.5, stage.y + stage.height * 0.5, { steps: 5 });
  await page.mouse.up();
  await page.getByTestId("review-menu").getByRole("button", { name: "Reviewed" }).click();
  await expect(progress).not.toContainText("0% of the drawing");
  await expect(page.getByTestId("review-area")).toHaveCount(1);
  expect(readFileSync(sheetFile(), "utf8")).toContain("review_areas:");

  // drag another box and add the instrument the read missed there
  await page.mouse.move(stage.x + stage.width * 0.55, stage.y + stage.height * 0.55);
  await page.mouse.down();
  await page.mouse.move(stage.x + stage.width * 0.6, stage.y + stage.height * 0.6, { steps: 5 });
  await page.mouse.up();
  await page.getByTestId("review-menu").getByRole("button", { name: "Add missed item here" }).click();
  await page.getByTestId("review-menu").getByLabel("Tag").fill("PT-130");
  await page.getByTestId("review-menu").getByRole("button", { name: "Add", exact: true }).click();
  await expect.poll(() => readFileSync(sheetFile(), "utf8")).toContain("tag: PT-130");

  // the area is listed and can be removed
  await page.getByRole("button", { name: "Marked areas" }).click();
  // (a reload right after the last change can redraw the panel under the click, so try again until it lands)
  const row = page.getByTestId("review-area-row");
  await expect(async () => {
    if (await row.count()) await row.getByRole("button", { name: "Remove" }).click({ timeout: 1000 });
    await expect(row).toHaveCount(0, { timeout: 2000 });
  }).toPass({ timeout: 15_000 });
  await expect(page.getByTestId("review-area")).toHaveCount(0, { timeout: 10_000 });
});
