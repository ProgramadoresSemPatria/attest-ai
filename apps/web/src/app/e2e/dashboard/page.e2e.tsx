import { Suspense } from "react";

import { DashboardFixture } from "./dashboardFixture";

/**
 * Test-only (served only by the end-to-end build, `ATTEST_E2E_PAGES=1`): the dashboard view with synthetic
 * fixtures, for the states no FastAPI route can produce yet. `?state=empty|in_progress|history|failed`.
 * Never a production route: the real dashboard shows its lists as unavailable until the BFF reads them.
 */
export default function DashboardFixturePage() {
  return (
    <Suspense fallback={null}>
      <DashboardFixture />
    </Suspense>
  );
}
