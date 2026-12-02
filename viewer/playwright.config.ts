import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  use: { viewport: { width: 1440, height: 900 }, acceptDownloads: true },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
});
