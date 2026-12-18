import { defineConfig, devices } from "@playwright/test";

const demoSpecs = ["demo.spec.ts", "demo-*.spec.ts"];

export default defineConfig({
  testDir: "e2e",
  projects: [
    {
      name: "chromium",
      testIgnore: demoSpecs,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      name: "demo",
      testMatch: demoSpecs,
      workers: 1,
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
