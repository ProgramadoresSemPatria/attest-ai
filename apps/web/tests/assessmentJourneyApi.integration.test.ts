// The candidate's journey through the BFF against a real FastAPI over HTTP, run in order through the real tRPC
// procedures on the consolidated contract (`docs/assessment-api.md`). Driven by
// `apps/api/tests/test_assessment_journey_bff.py`, which starts the API with scripted AI providers and passes
// three logged-in sessions as JSON in `ATTEST_JOURNEY_INTEGRATION`; skipped when that variable is unset, as in
// a plain `pnpm test`.
//
// The owner: start, the challenge read and one part run on its visible data, every part submitted, the first
// question prepared (the AI fails on every attempt, so no code is quoted), the next two from the AI, the end
// and the grade the server stores. Another account: start, abandon, and the waiting period on that track. A
// third: every part sent blank, so the assessment ends not passed with no interview. The results page's own
// steps (pending, retry, feedback, issue) are `assessmentResultsApi.integration.test.ts`'s.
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
  blankCookie: string;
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
  const blank = () => caller(f.blankCookie);
  const answer = (index: number) => {
    const text = f.answers[index];
    assert.ok(text);
    return text;
  };
  let sessionId = "";

  it("starts an assessment and finds the interview not submitted yet", async () => {
    const started = await owner().assessment.startAssessment({ track: "data_engineer" });
    assert.ok(started.status === "started");
    sessionId = started.assessmentId;
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "not_submitted", track: "data_engineer" });
    const overview = await owner().assessment.getOverview();
    assert.equal(overview.current?.assessmentId, sessionId);
    assert.equal(overview.current?.status, "in_progress");
    assert.deepEqual(overview.history, []);
    assert.deepEqual(
      overview.tracks.find((t) => t.track === "data_engineer"),
      { track: "data_engineer", availability: "in_progress" },
    );
  });

  it("reads the challenge: the deadline, the scenario and every SQL part with its starter query and visible tables, no answer key", async () => {
    const challenge = await owner().assessment.getChallenge({ sessionId });
    assert.ok(challenge.status === "open");
    assert.ok(challenge.scenario.length > 0);
    assert.ok(challenge.deadline !== null && Date.parse(challenge.deadline) > Date.now());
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

  it("runs one part on its visible data without submitting, and keeps another account out", async () => {
    const run = await owner().assessment.runPart({ sessionId, part: 1, code: f.solutions[0] ?? "" });
    assert.equal(run.visiblePass, true);
    assert.equal(run.error, null);
    assert.ok(run.rows !== null && run.rows.length > 0);
    assert.deepEqual(Object.keys(run).sort(), ["error", "rows", "truncated", "visiblePass"]);
    assert.deepEqual(await rejection(other().assessment.runPart({ sessionId, part: 1, code: "SELECT 1;" })), {
      code: "NOT_FOUND",
      apiCode: "NOT_FOUND",
    });
    assert.ok((await owner().assessment.getChallenge({ sessionId })).status === "open", "a run submitted the part");
  });

  it("answers a second start with the assessment already open (BR-014), creating nothing", async () => {
    assert.deepEqual(await owner().assessment.startAssessment({ track: "data_engineer" }), {
      status: "in_progress",
      assessmentId: sessionId,
    });
  });

  it("submits every part, and with no AI answering the first question is a prepared one, quoting no code", async () => {
    assert.deepEqual(await owner().assessment.submitSolution({ sessionId, solutions: f.solutions }), { status: "submitted" });
    const interview = await owner().assessment.getInterview({ sessionId });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 1);
    assert.equal(interview.question.total, 3);
    assert.equal(interview.question.quotedCode, null);
    assert.ok(interview.question.text.length > 0);
    assert.deepEqual(await owner().assessment.getChallenge({ sessionId }), { status: "submitted", id: sessionId, track: "data_engineer" });
  });

  it("answers the same codes again as submitted and different ones as already submitted, running nothing new", async () => {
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

  it("answers the first question and gets the second, then refuses another answer to the first", async () => {
    const interview = await owner().assessment.answerQuestion({ sessionId, number: 1, answer: answer(0) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 2);
    assert.deepEqual(await rejection(owner().assessment.answerQuestion({ sessionId, number: 1, answer: "Outra." })), {
      code: "CONFLICT",
      apiCode: "ASSESSMENT_STEP_CONFLICT",
    });
  });

  it("answers the second and gets the third, which the AI wrote about the submitted code", async () => {
    const interview = await owner().assessment.answerQuestion({ sessionId, number: 2, answer: answer(1) });
    assert.ok(interview.status === "question");
    assert.equal(interview.question.number, 3);
    assert.ok((interview.question.quotedCode ?? "").length > 0);
  });

  it("finishes the interview with the third answer; the report's grade ends the assessment as the server decided", async () => {
    assert.deepEqual(await owner().assessment.answerQuestion({ sessionId, number: 3, answer: answer(2) }), {
      status: "finished",
      track: "data_engineer",
    });
    assert.equal((await owner().assessment.getResults({ sessionId })).status, "pending");
    assert.equal((await owner().assessment.requestReport({ sessionId })).status, "ready");
    const results = await owner().assessment.getResults({ sessionId });
    assert.equal(results.interviewFinished, true);
    assert.equal(results.status, "passed");
    assert.ok(results.report);
    assert.equal(results.report.passed, true);
    assert.deepEqual(await owner().assessment.getChallenge({ sessionId }), { status: "ended", id: sessionId, track: "data_engineer" });
    assert.deepEqual(await owner().assessment.getInterview({ sessionId }), { status: "finished", track: "data_engineer" });
  });

  it("refuses another answer after the end (a conflict the screen reloads on)", async () => {
    const refused = await rejection(owner().assessment.answerQuestion({ sessionId, number: 3, answer: "Mais uma." }));
    assert.equal(refused.code, "CONFLICT");
  });

  it("keeps a finished assessment's result: abandoning it is a conflict, and the track waits before a new start", async () => {
    assert.deepEqual(await owner().assessment.abandonAssessment({ sessionId }), { status: "conflict", reason: "finished" });
    assert.equal((await owner().assessment.getResults({ sessionId })).status, "passed");
    const again = await owner().assessment.startAssessment({ track: "data_engineer" });
    assert.ok(again.status === "waiting_period");
    assert.ok(Date.parse(again.opensAt) > Date.now());
    const overview = await owner().assessment.getOverview();
    assert.equal(overview.current, null);
    assert.deepEqual(
      overview.history.map(({ assessmentId, status, hasReport }) => ({ assessmentId, status, hasReport })),
      [{ assessmentId: sessionId, status: "passed", hasReport: true }],
    );
    const waiting = overview.tracks.find((t) => t.track === "data_engineer");
    assert.ok(waiting?.availability === "waiting");
    assert.equal(Date.parse(waiting.opensAt), Date.parse(again.opensAt));
  });

  it("lets another account abandon its own assessment, which then waits on that track", async () => {
    const started = await other().assessment.startAssessment({ track: "data_engineer" });
    assert.ok(started.status === "started");
    assert.deepEqual(await rejection(owner().assessment.abandonAssessment({ sessionId: started.assessmentId })), {
      code: "NOT_FOUND",
      apiCode: "NOT_FOUND",
    });
    assert.deepEqual(await other().assessment.abandonAssessment({ sessionId: started.assessmentId }), { status: "abandoned" });
    assert.equal((await other().assessment.getResults({ sessionId: started.assessmentId })).status, "abandoned");
    assert.deepEqual(await other().assessment.getInterview({ sessionId: started.assessmentId }), {
      status: "finished",
      track: "data_engineer",
    });
    assert.ok((await other().assessment.startAssessment({ track: "data_engineer" })).status === "waiting_period");
    const overview = await other().assessment.getOverview();
    assert.deepEqual(
      overview.history.map(({ assessmentId, status }) => ({ assessmentId, status })),
      [{ assessmentId: started.assessmentId, status: "abandoned" }],
    );
    assert.ok(!JSON.stringify(overview).includes(sessionId), "another account's assessment was listed");
  });

  it("sends every part blank: nothing answered ends the assessment not passed, with no interview", async () => {
    const started = await blank().assessment.startAssessment({ track: "data_engineer" });
    assert.ok(started.status === "started");
    const blanks = f.solutions.map(() => "");
    assert.deepEqual(await blank().assessment.submitSolution({ sessionId: started.assessmentId, solutions: blanks }), {
      status: "finished",
    });
    const results = await blank().assessment.getResults({ sessionId: started.assessmentId });
    assert.equal(results.status, "not_passed");
    assert.deepEqual(results.notPassedReasons, ["nothing_answered"]);
    assert.equal(results.interviewFinished, true);
    assert.deepEqual(await blank().assessment.getInterview({ sessionId: started.assessmentId }), {
      status: "finished",
      track: "data_engineer",
    });
  });
});
