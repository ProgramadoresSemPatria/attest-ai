// The interview screen (BR-006): one answer per question, never lost and never sent twice.
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { InterviewPageClient } from "@/app/assessment/[sessionId]/interview/interviewPageClient";
import type { Interview } from "@/schemas/assessment";

import { redirect, router } from "./support/navigation";
import { mockExamBrowser } from "./support/examBrowser";
import { apiError, held, renderApp, type Script } from "./support/renderApp";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const track = "data_engineer";
const FINISHED: Interview = { status: "finished", track };

function question(number: number, quotedCode: string | null = "SELECT 1"): Interview {
  return { status: "question", track, question: { number, total: 2, part: 1, quotedCode, text: `Question ${number}?` } };
}

function openInterview(script: Script) {
  mockExamBrowser();
  return renderApp(<InterviewPageClient sessionId={ID} />, { "auth.getSession": () => null, ...script });
}

async function enterInterview(script: Script) {
  const app = openInterview(script);
  await app.user.click(await screen.findByRole("button", { name: "Entrar na prova" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
  return app;
}

const field = () => screen.getByLabelText<HTMLTextAreaElement>("Sua resposta");
const send = () => screen.getByRole<HTMLButtonElement>("button", { name: "Responder" });

describe("answering (BR-006)", () => {
  it("does not send a blank answer", async () => {
    const { user } = await enterInterview({ "assessment.getInterview": () => question(1) });
    await screen.findByText("Question 1?");
    await user.type(field(), "   ");
    expect(send().disabled).toBe(true);
  });

  it("sends the answer once, then shows the next question with an empty field", async () => {
    const { answer, release } = held<Interview>();
    const { user, sentTo } = await enterInterview({
      "assessment.getInterview": () => question(1),
      "assessment.answerQuestion": () => answer,
    });
    await screen.findByText("Pergunta 1 de 2");
    await user.type(field(), "Because of ties.");
    await user.click(send());
    const sending = await screen.findByRole<HTMLButtonElement>("button", { name: "Enviando…" });
    expect(sending.disabled).toBe(true);
    expect(field().readOnly).toBe(true);

    release(question(2));
    expect(await screen.findByText("Question 2?")).toBeTruthy();
    expect(field().value).toBe("");
    expect(sentTo("assessment.answerQuestion")).toEqual([{ sessionId: ID, number: 1, answer: "Because of ties." }]);
  });

  it("goes to the results after the last answer", async () => {
    const { user } = await enterInterview({
      "assessment.getInterview": () => question(2),
      "assessment.answerQuestion": () => FINISHED,
    });
    await screen.findByText("Question 2?");
    await user.type(field(), "Because of ties.");
    await user.click(send());
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith(`/results/${ID}`));
  });

  it("keeps the answer in the field when sending it fails", async () => {
    const { user } = await enterInterview({
      "assessment.getInterview": () => question(1),
      "assessment.answerQuestion": () => {
        throw apiError(500, "INTERNAL_ERROR");
      },
    });
    await screen.findByText("Question 1?");
    await user.type(field(), "Because of ties.");
    await user.click(send());
    expect(await screen.findByText(/^Sua resposta não foi enviada\./)).toBeTruthy();
    expect(field().value).toBe("Because of ties.");
  });

  it("shows the current question when another tab already answered this one", async () => {
    const stored = [question(1), question(2)];
    const { user } = await enterInterview({
      "assessment.getInterview": () => stored.shift() ?? question(2),
      "assessment.answerQuestion": () => {
        throw apiError(409, "ASSESSMENT_STEP_CONFLICT");
      },
    });
    await screen.findByText("Question 1?");
    await user.type(field(), "Because of ties.");
    await user.click(send());
    expect(await screen.findByText("Question 2?")).toBeTruthy();
    expect(field().value).toBe("");
  });
});

describe("when the AI does not answer", () => {
  it("marks a prepared question, which quotes no code", async () => {
    await enterInterview({ "assessment.getInterview": () => question(1, null) });
    expect(await screen.findByText("Pergunta preparada sobre a parte 1 do desafio")).toBeTruthy();
  });

  it("asks again for a missing question without sending any answer", async () => {
    const { user, sentTo } = openInterview({
      "assessment.getInterview": () => ({ status: "waiting", track }),
      "assessment.askQuestion": () => question(1),
    });
    await user.click(await screen.findByRole("button", { name: "Tentar de novo" }));
    await user.click(await screen.findByRole("button", { name: "Entrar na prova" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
    expect(await screen.findByText("Question 1?")).toBeTruthy();
    expect(sentTo("assessment.askQuestion")).toEqual([{ sessionId: ID }]);
    expect(sentTo("assessment.answerQuestion")).toEqual([]);
  });
});

describe("where the page goes", () => {
  it.each([
    ["a finished interview", FINISHED, `/results/${ID}`],
    ["a challenge not submitted yet", { status: "not_submitted", track } as Interview, `/assessment/${ID}`],
  ])("sends %s to its own page", async (_name, interview, url) => {
    openInterview({ "assessment.getInterview": () => interview });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith(url));
  });
});
