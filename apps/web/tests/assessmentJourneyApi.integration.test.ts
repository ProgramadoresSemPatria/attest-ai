// The candidate's journey through the BFF against a real FastAPI over HTTP: start, the interview, the results,
// issue and abandon, run in order through the real tRPC procedures. Driven by
// `apps/api/tests/test_assessment_journey_bff.py`, which starts the API with scripted AI providers and passes
// two logged-in sessions as JSON in `ATTEST_JOURNEY_INTEGRATION`; skipped when that variable is unset, as in a
// plain `pnpm test`.
//
// The web's challenge screen still sends sample data, so the solutions go to FastAPI's submit route directly,
// as the screen will once it reads parts. The script the API runs: the first question fails on every attempt
// (submit answers 503 with the solutions stored), then answers; the third question fails once the same way
// (the second answer is stored, its question is not). Grading and feedback answer at once.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

interface Fixture {
  api: string;
  origin: string;
  ownerCookie: string;
  otherCookie: string;
  solutions: string[];
  answers: string[];
}

const raw = process.env.ATTEST_JOURNEY_INTEGRATION;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

function caller(cookie: string) {
  if (!fixture) throw new Error("no fixture");
  const forwardHeaders = new Headers({ origin: fixture.origin, cookie });
  return appRouter.createCaller({ forwardHeaders, setCookies: [] as string[] });
}

async function rejection(work: Promise<unknown>): Promise<{ code: TRPCError["code"]; apiCode: string | null }> {
  try {
    await work;
  } catch (error) {
    assert.ok(error instanceof TRPCError, `expected a TRPCError, got ${String(error)}`);
    return { code: error.code, apiCode: error.cause instanceof ApiError ? error.cause.code : null };
  }
  assert.fail("expected the call to fail");
}

describe("the candidate's journey through the BFF against a running FastAPI", { skip: fixture ? false : "ATTEST_JOURNEY_INTEGRATION is not set" }, () => {
  const f = fixture as Fixture;
  const owner = () => caller(f.ownerCookie);
  const other = () => caller(f.otherCookie);
  const answer = (index: number) => {
    const text = f.answers[index];
    assert.ok(text);
    return text;
  };
  let sessionId = "";

  it("starts an assessment and finds the interview not submitted yet", async () => {
    const started = await owner().assessment.startAssessment({ track: "data_engineer" });
    assert.equal(started.status, "started");
    assert.ok(started.status === "started");
    sessionId = started.assessmentId;
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "not_submitted", track: "data_engineer" });
  });

  it("answers a second start with the assessment already open (BR-014), creating nothing", async () => {
    assert.deepEqual(await owner().assessment.startAssessment({ track: "data_engineer" }), {
      status: "in_progress",
      assessmentId: sessionId,
    });
  });

  it("shows the interview waiting when the submission is stored but its first question is not", async () => {
    const response = await fetch(`${f.api}/api/v1/challenge/submit`, {
      method: "POST",
      headers: { "content-type": "application/json", origin: f.origin, cookie: f.ownerCookie },
      body: JSON.stringify({ assessmentId: sessionId, solutions: f.solutions }),
    });
    assert.equal(response.status, 503);
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "waiting", track: "data_engineer" });
  });

  it("asks for the missing question and shows it with its turn and the cited snippet", async () => {
    const interview = await owner().assessment.askQuestion({ sessionId });
    assert.equal(interview.status, "question");
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 1);
    assert.ok(interview.question.text.length > 0 && interview.question.quotedCode.length > 0);
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), interview);
  });

  it("keeps another account out of every interview step (404)", async () => {
    assert.deepEqual(await rejection(other().assessment.getInterview({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
    assert.deepEqual(await rejection(other().assessment.answerQuestion({ sessionId, answer: "Intruso." })), {
      code: "NOT_FOUND",
      apiCode: "NOT_FOUND",
    });
    assert.deepEqual(await rejection(other().assessment.askQuestion({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
  });

  it("answers the first question and gets the second", async () => {
    const interview = await owner().assessment.answerQuestion({ sessionId, answer: answer(0) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 2);
  });

  it("keeps a missing third question an error (503), then resumes it with the same answer, sent once", async () => {
    assert.deepEqual(await rejection(owner().assessment.answerQuestion({ sessionId, answer: answer(1) })), {
      code: "SERVICE_UNAVAILABLE",
      apiCode: "SERVICE_UNAVAILABLE",
    });
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "waiting", track: "data_engineer" });
    const interview = await owner().assessment.answerQuestion({ sessionId, answer: answer(1) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 3);
  });

  it("finishes the interview with the third answer, the status still in progress (no pass decided, D-03)", async () => {
    assert.deepEqual(await owner().assessment.answerQuestion({ sessionId, answer: answer(2) }), {
      status: "finished",
      track: "data_engineer",
    });
    const results = await owner().assessment.getResults({ sessionId });
    assert.equal(results.status, "in_progress");
    assert.equal(results.interviewFinished, true);
  });

  it("refuses an answer after the end with FastAPI's INTERVIEW_OVER", async () => {
    assert.deepEqual(await rejection(owner().assessment.answerQuestion({ sessionId, answer: "Mais uma." })), {
      code: "CONFLICT",
      apiCode: "INTERVIEW_OVER",
    });
  });

  it("then grades the report and writes the feedback through the results procedures, and issue stays refused", async () => {
    const report = await owner().assessment.requestReport({ sessionId });
    assert.equal(report.status, "ready");
    const feedback = await owner().assessment.requestFeedback({ sessionId });
    assert.equal(feedback.status, "ready");
    const results = await owner().assessment.getResults({ sessionId });
    assert.ok(results.report && results.feedback);
    assert.equal(results.status, "in_progress");
    assert.deepEqual(await owner().certificate.issueCertificate({ assessmentId: sessionId }), {
      status: "not_eligible",
      reason: "not_finished",
    });
  });

  it("keeps another account from abandoning it (404)", async () => {
    assert.deepEqual(await rejection(other().assessment.abandonAssessment({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
  });

  it("abandons it: the results read abandoned and the interview takes no answer", async () => {
    assert.deepEqual(await owner().assessment.abandonAssessment({ sessionId }), { status: "abandoned" });
    assert.equal((await owner().assessment.getResults({ sessionId })).status, "abandoned");
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "finished", track: "data_engineer" });
  });

  it("starts a new assessment once the old one ended", async () => {
    const started = await owner().assessment.startAssessment({ track: "data_engineer" });
    assert.ok(started.status === "started");
    assert.notEqual(started.assessmentId, sessionId);
    assert.deepEqual(await owner().assessment.getInterview({ sessionId: started.assessmentId }), {
      status: "not_submitted",
      track: "data_engineer",
    });
  });
});
