import { defineConfig } from "@playwright/test";

import { stack } from "./tests/journeys/support/stack";

// The browser journeys (`tests/journeys/**/*.spec.ts`) on a desktop and on a phone. Not run by hand: pytest starts
// the real services, then calls this with one project at a time (`apps/api/tests/test_journeys_e2e.py`).
export default defineConfig({
  testDir: "tests/journeys",
  // The scripted AI answers in order, so one test at a time. No retry: a flaky journey is a failure to look at.
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["json", { outputFile: stack.report }]],
  use: {
    baseURL: stack.web,
    locale: "pt-BR",
    // What CI keeps from a failed run (synthetic accounts and throwaway services only).
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    // The Chrome already on the machine, with its sandbox on: nothing is downloaded.
    launchOptions: {
      executablePath: stack.chrome,
      chromiumSandbox: true,
      args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    },
  },
  // Each run clears its own project's folder only, so the second keeps what the first left.
  projects: [
    {
      name: "desktop",
      outputDir: "test-results/desktop",
      use: { viewport: { width: 1280, height: 800 } },
    },
    {
      name: "mobile",
      outputDir: "test-results/mobile",
      use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
    },
  ],
});
