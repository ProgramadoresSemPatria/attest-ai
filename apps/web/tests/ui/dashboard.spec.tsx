// `/` for a logged-in candidate: abandoning the assessment in progress (BR-014) and logging out (BR-012). The
// lists' markup is covered by `tests/candidateDashboard.test.tsx`.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HomePageClient } from "@/app/homePageClient";
import type { AssessmentOverview } from "@/schemas/assessmentOverview";

import { apiError, renderApp, type Script } from "./support/renderApp";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const EMAIL = "candidate@example.com";
const IN_PROGRESS: AssessmentOverview = {
  current: { assessmentId: ID, track: "data_engineer", status: "submitted", startedAt: "2026-12-13T12:00:00Z", deadline: null },
  history: [],
  waitDays: { sameTrack: 7, otherTracks: 7 },
  tracks: [
    { track: "data_engineer", availability: "in_progress" },
    { track: "ai_engineer", availability: "in_progress" },
    { track: "full_stack_engineer", availability: "in_progress" },
  ],
};
const NONE: AssessmentOverview = { ...IN_PROGRESS, current: null };

async function openDashboard(script: Script = {}) {
  const app = renderApp(<HomePageClient landing={<p>Landing</p>} hasSessionCookie origin="http://localhost:3000" />, {
    "auth.getSession": () => ({ id: ID, email: EMAIL, emailVerified: true, hasPassword: true }),
    "account.getCandidateName": () => ({ name: "Synthetic Candidate" }),
    "assessment.getOverview": () => IN_PROGRESS,
    "certificate.listMine": () => ({ items: [], nextCursor: null }),
    ...script,
  });
  await screen.findByRole("button", { name: "Abandonar" });
  return app;
}

async function abandon({ user }: Awaited<ReturnType<typeof openDashboard>>, choice: string) {
  await user.click(screen.getByRole("button", { name: "Abandonar" }));
  const dialog = await screen.findByRole("alertdialog");
  await user.click(within(dialog).getByRole("button", { name: choice }));
}

describe("abandoning (BR-014)", () => {
  it("asks first, and abandons nothing when the candidate goes on", async () => {
    const app = await openDashboard();
    await abandon(app, "Continuar avaliação");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(app.sentTo("assessment.abandonAssessment")).toEqual([]);
  });

  it("abandons once confirmed and shows what the server then stores", async () => {
    let overview = IN_PROGRESS;
    const app = await openDashboard({
      "assessment.getOverview": () => overview,
      "assessment.abandonAssessment": () => {
        overview = NONE;
        return { status: "abandoned" };
      },
    });
    await abandon(app, "Abandonar avaliação");
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Abandon/ })).toBeNull());
    expect(app.sentTo("assessment.abandonAssessment")).toEqual([{ sessionId: ID }]);
  });

  it("keeps the assessment on the screen when abandoning fails", async () => {
    const app = await openDashboard({
      "assessment.abandonAssessment": () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    });
    await abandon(app, "Abandonar avaliação");
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Abandonar" })).toBeTruthy();
  });
});

describe("logging out (BR-012)", () => {
  it.each([
    ["succeeds", () => undefined],
    [
      "fails",
      () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    ],
  ])("gives way to the landing and drops the account's data when the call %s", async (_name, logout) => {
    const { user, queryClient } = await openDashboard({ "auth.logout": logout });
    await user.click(screen.getByRole("button", { name: /conta/i }));
    await user.click(await screen.findByRole("menuitem", { name: "Sair" }));
    expect(await screen.findByText("Landing")).toBeTruthy();
    const cached = queryClient.getQueryCache().getAll().map((query) => query.state.data);
    expect(cached).toEqual([null]);
  });
});
