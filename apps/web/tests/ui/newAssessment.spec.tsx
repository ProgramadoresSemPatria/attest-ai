// Starting an assessment: the track, the rules, and each refusal of BR-014 as the candidate reads it.
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { NewAssessmentPageClient } from "@/app/assessment/new/newAssessmentPageClient";
import type { AssessmentOverview } from "@/schemas/assessmentOverview";

import { redirect, router } from "./support/navigation";
import { mockExamBrowser } from "./support/examBrowser";
import { apiError, renderApp, type Script } from "./support/renderApp";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const ACCOUNT = { id: ID, email: "candidate@example.com", emailVerified: true, hasPassword: true };
const OVERVIEW: AssessmentOverview = {
  current: null,
  history: [],
  waitDays: { sameTrack: 7, otherTracks: 7 },
  tracks: [
    { track: "data_engineer", availability: "open" },
    { track: "ai_engineer", availability: "unavailable" },
    { track: "full_stack_engineer", availability: "unavailable" },
  ],
};

function openPage(script: Script = {}) {
  return renderApp(<NewAssessmentPageClient />, {
    "auth.getSession": () => ACCOUNT,
    "assessment.getOverview": () => OVERVIEW,
    ...script,
  });
}

async function start(script: Script) {
  mockExamBrowser();
  const app = openPage(script);
  await app.user.click(await screen.findByRole("button", { name: "Continuar" }));
  const generate = await screen.findByRole<HTMLButtonElement>("button", { name: "Gerar desafio" });
  await waitFor(() => expect(generate.disabled).toBe(false));
  await app.user.click(generate);
  return app;
}

describe("choosing the track (BR-001)", () => {
  it("chooses the only open track, and lets no closed one be picked", async () => {
    const { sentTo } = openPage();
    const open = await screen.findByRole<HTMLInputElement>("radio", { name: /^Data Engineer/ });
    expect(open.checked).toBe(true);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /^AI Engineer/ }).disabled).toBe(true);
    expect(sentTo("assessment.startAssessment")).toEqual([]);
  });

  it("shows a failed read as such, never as closed tracks, and reads again on request", async () => {
    let up = false;
    const { user } = openPage({
      "assessment.getOverview": () => {
        if (!up) throw apiError(503, "SERVICE_UNAVAILABLE");
        return OVERVIEW;
      },
    });
    const retry = await screen.findByRole("button", { name: "Tentar de novo" });
    expect(screen.queryByRole("radio")).toBeNull();
    up = true;
    await user.click(retry);
    expect(await screen.findByRole("radio", { name: /^Data Engineer/ })).toBeTruthy();
  });

  it("sends a logged-out visitor to the login", async () => {
    openPage({ "auth.getSession": () => null });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/login"));
  });
});

describe("starting (BR-014)", () => {
  it("starts the chosen track and opens its challenge", async () => {
    const { sentTo } = await start({
      "assessment.startAssessment": () => ({ status: "started", assessmentId: ID }),
    });
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/assessment/${ID}`));
    expect(sentTo("assessment.startAssessment")).toEqual([{ track: "data_engineer" }]);
  });

  it("links to the assessment already in progress instead of starting another", async () => {
    await start({ "assessment.startAssessment": () => ({ status: "in_progress", assessmentId: ID }) });
    const resume = await screen.findByRole<HTMLAnchorElement>("link", { name: "Retomar" });
    expect(resume.getAttribute("href")).toBe(`/assessment/${ID}`);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("says when a track in its waiting period opens", async () => {
    await start({
      "assessment.startAssessment": () => ({ status: "waiting_period", opensAt: "2027-01-12T15:00:00Z" }),
    });
    expect(await screen.findByText(/^Uma nova avaliação de Data Engineer abre em 12\/01\/2027/)).toBeTruthy();
  });

  it("says nothing was started when no challenge could be generated, and lets the candidate try again", async () => {
    await start({
      "assessment.startAssessment": () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    });
    expect(await screen.findByText("Não conseguimos gerar o desafio agora.")).toBeTruthy();
    expect(screen.getByText(/^Nada foi iniciado\./)).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Gerar desafio" }).disabled).toBe(false);
  });
});
