// The candidate's journey through the BFF against a real FastAPI over HTTP: start, the interview, the results,
// issue and abandon, run in order through the real tRPC procedures. Driven by
// `apps/api/tests/test_assessment_journey_bff.py`, which starts the API with scripted AI providers and passes
// two logged-in sessions as JSON in `ATTEST_JOURNEY_INTEGRATION`; skipped when that variable is unset, as in a
// plain `pnpm test`.
//
// The challenge is read and the solutions sent through the challenge screen's own procedures. The script the
// API runs: the first question fails on every attempt (submit answers 503 with the solutions stored, which
// the BFF reads as submitted), then answers; the third question fails once the same way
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

  it("reads the challenge: the scenario and every part with its starter query and visible tables, no answer key", async () => {
    const challenge = await owner().assessment.getChallenge({ sessionId });
    assert.equal(challenge.status, "open");
    assert.ok(challenge.status === "open");
    assert.ok(challenge.scenario.length > 0);
    assert.equal(challenge.parts.length, f.solutions.length);
    challenge.parts.forEach((part, index) => {
      assert.equal(part.number, index + 1);
      assert.ok(part.statement.length > 0 && part.starterCode.length > 0);
      assert.ok(part.kind === "sql");
      assert.ok(part.tables.length > 0);
      for (const table of part.tables) {
        for (const row of table.previewRows) assert.equal(row.length, table.columns.length);
      }
    });
    assert.deepEqual(Object.keys(challenge).sort(), ["deadline", "id", "parts", "scenario", "status", "track"]);
    assert.deepEqual(await rejection(other().assessment.getChallenge({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
  });

  it("answers a second start with the assessment already open (BR-014), creating nothing", async () => {
    assert.deepEqual(await owner().assessment.startAssessment({ track: "data_engineer" }), {
      status: "in_progress",
      assessmentId: sessionId,
    });
  });

  it("submits every part through the procedure: stored with its first question missing, so submitted and waiting", async () => {
    assert.deepEqual(await owner().assessment.submitSolution({ sessionId, solutions: f.solutions }), { status: "submitted" });
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "waiting", track: "data_engineer" });
    assert.deepEqual(await owner().assessment.getChallenge({ sessionId }), { status: "submitted", id: sessionId, track: "data_engineer" });
  });

  it("asks for the missing question and shows it with its turn and the cited snippet", async () => {
    const interview = await owner().assessment.askQuestion({ sessionId });
    assert.equal(interview.status, "question");
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 1);
    assert.ok(interview.question.text.length > 0 && (interview.question.quotedCode ?? "").length > 0);
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), interview);
  });

  it("answers the same solutions again as submitted and different ones as already submitted, running nothing new", async () => {
    assert.deepEqual(await owner().assessment.submitSolution({ sessionId, solutions: f.solutions }), { status: "submitted" });
    const different = f.solutions.map((solution) => `${solution}\n-- outra versão`);
    assert.deepEqual(await owner().assessment.submitSolution({ sessionId, solutions: different }), { status: "already_submitted" });
  });

  it("keeps another account out of every interview step (404)", async () => {
    assert.deepEqual(await rejection(other().assessment.getInterview({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
    assert.deepEqual(await rejection(other().assessment.answerQuestion({ sessionId, number: 1, answer: "Intruso." })), {
      code: "NOT_FOUND",
      apiCode: "NOT_FOUND",
    });
    assert.deepEqual(await rejection(other().assessment.askQuestion({ sessionId })), { code: "NOT_FOUND", apiCode: "NOT_FOUND" });
  });

  it("answers the first question and gets the second", async () => {
    const interview = await owner().assessment.answerQuestion({ sessionId, number: 1, answer: answer(0) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 2);
  });

  it("keeps a missing third question an error (503), then resumes it with the same answer, sent once", async () => {
    assert.deepEqual(await rejection(owner().assessment.answerQuestion({ sessionId, number: 2, answer: answer(1) })), {
      code: "SERVICE_UNAVAILABLE",
      apiCode: "SERVICE_UNAVAILABLE",
    });
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "waiting", track: "data_engineer" });
    const interview = await owner().assessment.answerQuestion({ sessionId, number: 2, answer: answer(1) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 3);
  });

  it("finishes the interview with the third answer, the status still in progress (no pass decided, D-03)", async () => {
    assert.deepEqual(await owner().assessment.answerQuestion({ sessionId, number: 3, answer: answer(2) }), {
      status: "finished",
      track: "data_engineer",
    });
    const results = await owner().assessment.getResults({ sessionId });
    assert.equal(results.status, "in_progress");
    assert.equal(results.interviewFinished, true);
  });

  it("refuses another answer to the last question after the end (a conflict the screen reloads on)", async () => {
    assert.deepEqual(await rejection(owner().assessment.answerQuestion({ sessionId, number: 3, answer: "Mais uma." })), {
      code: "CONFLICT",
      apiCode: "ASSESSMENT_STEP_CONFLICT",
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
