import type { NextConfig } from "next";

import { securityHeaders } from "./src/constants/securityHeaders";

// Opt-in end-to-end build only (`ATTEST_E2E_PAGES=1 pnpm build`, then `next start` with the same variable):
// test-only pages (`page.e2e.tsx`, not routes under the default extensions) become routes, and the build goes
// to `.next-e2e`, so the normal build in `.next` never contains them. Unset, nothing changes.
const E2E_PAGES = process.env.ATTEST_E2E_PAGES === "1";

const nextConfig: NextConfig = {
  ...(E2E_PAGES ? { pageExtensions: ["tsx", "ts", "jsx", "js", "e2e.tsx"], distDir: ".next-e2e" } : {}),
  bundlePagesRouterDependencies: true,
  // Playwright reads its registry dynamically, outside Next's static trace.
  outputFileTracingIncludes: { "/api/certificate-pdf": ["./node_modules/playwright-core/browsers.json"] },
  serverExternalPackages: ["playwright-core"],
  output: "standalone",
  cacheComponents: true,
  partialPrefetching: true,
  headers: async () => [{ source: "/:path*", headers: securityHeaders(process.env.NODE_ENV === "development") }],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
