import { defineConfig, devices } from "@playwright/test";
import process from "node:process";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:8010",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "uv run python scripts/e2e_server.py",
    cwd: "..",
    url: "http://127.0.0.1:8010/health",
    reuseExistingServer: process.env.CI !== "true",
    timeout: 180_000,
    stdout: "pipe",
    stderr: "pipe",
  },
});
