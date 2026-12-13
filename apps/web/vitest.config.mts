import { fileURLToPath } from "node:url";

import { defineConfig } from "vitest/config";
import type { Reporter } from "vitest/node";

// Vitest exits 0 when tests are skipped. These need no service, so in CI a skipped one is a mistake and fails the
// run. Not locally: `vitest -t <name>` skips every other test.
const failOnSkip: Reporter = {
  onTestRunEnd(modules) {
    const skipped = modules.flatMap((module) => [...module.children.allTests("skipped")]);
    if (skipped.length === 0) return;
    console.error(`Skipped tests fail the run in CI:\n${skipped.map((test) => `- ${test.fullName}`).join("\n")}`);
    process.exitCode = 1;
  },
};

// The interaction tests only (`pnpm test:ui`): components and hooks in jsdom, `tests/ui/**/*.spec.tsx`. Everything
// else in tests/ is `node --test` (`pnpm test`), which picks `*.test.{ts,tsx}`: the two suffixes never overlap.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    environment: "jsdom",
    environmentOptions: { jsdom: { url: "http://localhost:3000" } },
    include: ["tests/ui/**/*.spec.tsx"],
    setupFiles: ["./tests/ui/support/setup.ts"],
    // A run with no test, or with a leftover `.only`, fails instead of passing on less than it seems to cover.
    passWithNoTests: false,
    allowOnly: false,
    restoreMocks: true,
    // The first test of a file also waits for its imports, slow on a cold CI runner.
    testTimeout: 15_000,
    reporters: process.env.CI ? ["default", "github-actions", failOnSkip] : ["default"],
  },
});
