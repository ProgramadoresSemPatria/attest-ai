// The BFF side of the steps between the start and the results (start, interview, abandon), run through the
// real tRPC router with `fetch` replaced by a scripted FastAPI. Every answer is a synthetic fixture shaped
// like the assessment contract (`docs/assessment-api.md`); `assessmentJourneyApi.integration.test.ts` runs
// the same procedures against the real API.
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

import { at } from "./support/at";

const API = "http://fastapi.test";
const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const OTHER_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";
const ANSWER = "Filtrei antes de agrupar para não somar reembolsos.";

function turn(number: number, answer: string | null, source: "ai" | "prepared" = "ai") {
  return {
    turn: number,
    part: 1,
    question: `Pergunta ${number}?`,
    source,
    citation: source === "ai" ? { line_start: number, line_end: number, snippet: `trecho ${number}` } : null,
    answer,
  };
}

// What the view carries that the interview never needs: it must not reach the browser.
const SUBMISSION = {
  parts: [{ part: 1, code: "SENTINEL-CODE", answered: true, visible_pass: true, visible_error: null, hidden_passed: 3, hidden_total: 5 }],
  executions: 1,
  submitted_at: "2026-12-11T10:05:00Z",
};

function view(overrides: Record<string, unknown> = {}) {
  return {
    id: ID,
    track: "data_engineer",
    status: "interviewing",
    started_at: "2026-12-11T10:00:00Z",
    deadline: "2026-12-11T11:00:00Z",
    ended_at: null,
    scenario: "SENTINEL-SCENARIO",
    parts: [],
    submission: SUBMISSION,
    turns: [turn(1, "Primeira resposta."), turn(2, null)],
    questions_total: 3,
    interview_finished: false,
    report: null,
    feedback: null,
    ...overrides,
  };
}

function step(assessment: Record<string, unknown>) {
  const turns = assessment.turns as Array<{ answer: string | null }>;
  const open = turns.at(-1)?.answer === null ? turns.at(-1) : null;
  return { assessment, question: open ?? null, interview_finished: assessment.interview_finished };
}

type Recorded = { url: string; method: string; headers: Headers; body: string | null };
type Scripted = { status: number; body?: unknown };

let calls: Recorded[] = [];
let script: Scripted[] = [];
const originalFetch = globalThis.fetch;
const originalError = console.error;

beforeEach(() => {
  calls = [];
  script = [];
  process.env.API_URL = API;
  globalThis.fetch = async (input, init) => {
    calls.push({
      url: String(input),
      method: init?.method ?? "GET",
      headers: new Headers(init?.headers),
      body: typeof init?.body === "string" ? init.body : null,
    });
    const next = script.shift();
    if (!next) throw new Error("FastAPI was called more often than scripted.");
    return new Response(next.body === undefined ? null : JSON.stringify(next.body), {
      status: next.status,
      headers: { "content-type": "application/json" },
    });
  };
  console.error = () => undefined;
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  console.error = originalError;
  delete process.env.API_URL;
});

function api(cookie: string | null = SESSION) {
  const forwardHeaders = new Headers({ origin: "https://attest.example" });
  if (cookie) forwardHeaders.set("cookie", cookie);
  return appRouter.createCaller({ forwardHeaders, setCookies: [] });
}

function errorBody(code: string, extra: Record<string, unknown> = {}) {
  return { error: { code, message: "synthetic message", ...extra } };
}

async function rejectsWith(promise: Promise<unknown>, code: TRPCError["code"], apiCode?: string) {
  await assert.rejects(promise, (error: unknown) => {
    assert.ok(error instanceof TRPCError, `expected a TRPCError, got ${String(error)}`);
    assert.equal(error.code, code);
    if (apiCode) {
      assert.ok(error.cause instanceof ApiError);
      assert.equal(error.cause.code, apiCode);
    }
    return true;
  });
}

const body = (call: Recorded): unknown => JSON.parse(call.body ?? "null");

describe("assessment.getInterview", () => {
  it("reads the session's own assessment and returns the open question, its turn and the cited snippet", async () => {
    script = [{ status: 200, body: view() }];
    const interview = await api().assessment.getInterview({ sessionId: ID });

    assert.deepEqual(interview, {
      status: "question",
      track: "data_engineer",
      question: { number: 2, total: 3, part: 1, quotedCode: "trecho 2", text: "Pergunta 2?" },
    });
    const call = at(calls, 0);
    assert.equal(call.method, "GET");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}`);
    assert.equal(call.headers.get("cookie"), SESSION);
    assert.ok(!JSON.stringify(interview).includes("SENTINEL"), "the challenge or the submission reached the browser");
  });

  it("says finished once FastAPI marks the interview finished, whatever the status (no pass decided here)", async () => {
    script = [{ status: 200, body: view({ turns: [turn(1, "a"), turn(2, "b"), turn(3, "c")], interview_finished: true }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "finished", track: "data_engineer" });
  });

  it("says finished for an assessment that ended before its interview did (abandoned)", async () => {
    script = [{ status: 200, body: view({ status: "abandoned", ended_at: "2026-12-11T10:20:00Z" }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "finished", track: "data_engineer" });
  });

  it("says waiting when a solution is in but no question is open (the AI failed to write it)", async () => {
    script = [{ status: 200, body: view({ turns: [turn(1, "Primeira resposta.")] }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "waiting", track: "data_engineer" });
    script = [{ status: 200, body: view({ turns: [] }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "waiting", track: "data_engineer" });
  });

  it("returns a prepared question (no AI answered) with no quoted code, and the part it is about", async () => {
    script = [{ status: 200, body: view({ turns: [{ ...turn(1, null, "prepared"), part: 2 }], questions_total: 2 }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), {
      status: "question",
      track: "data_engineer",
      question: { number: 1, total: 2, part: 2, quotedCode: null, text: "Pergunta 1?" },
    });
  });

  for (const status of ["pending", "passed", "not_passed"]) {
    it(`says finished for a ${status} assessment: the results are next`, async () => {
      script = [{ status: 200, body: view({ status, turns: [turn(1, "a"), turn(2, "b")] }) }];
      assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "finished", track: "data_engineer" });
    });
  }

  it("refuses an AI turn with a citation outside the contract as a bad gateway", async () => {
    script = [{ status: 200, body: view({ turns: [{ ...turn(1, null), citation: { snippet: "x" } }] }) }];
    await rejectsWith(api().assessment.getInterview({ sessionId: ID }), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
  });

  it("says not submitted before any solution", async () => {
    script = [{ status: 200, body: view({ status: "in_progress", submission: null, turns: [], questions_total: 0 }) }];
    assert.deepEqual(await api().assessment.getInterview({ sessionId: ID }), { status: "not_submitted", track: "data_engineer" });
  });

  it("refuses without a session, without calling FastAPI", async () => {
    await rejectsWith(api(null).assessment.getInterview({ sessionId: ID }), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  it("keeps FastAPI's 404 for another account's or an unknown assessment", async () => {
    script = [{ status: 404, body: errorBody("NOT_FOUND") }];
    await rejectsWith(api().assessment.getInterview({ sessionId: OTHER_ID }), "NOT_FOUND", "NOT_FOUND");
  });

  it("refuses an answer outside the contract (a fourth turn) as a bad gateway", async () => {
    script = [{ status: 200, body: view({ turns: [turn(1, "a"), turn(2, "b"), turn(3, "c"), turn(4, null)] }) }];
    await rejectsWith(api().assessment.getInterview({ sessionId: ID }), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
  });
});

describe("assessment.answerQuestion", () => {
  it("sends the answer to the question's number as FastAPI's turn and returns the next question", async () => {
    const after = view({ turns: [turn(1, "Primeira resposta."), turn(2, ANSWER), turn(3, null)] });
    script = [{ status: 200, body: step(after) }];
    const interview = await api().assessment.answerQuestion({ sessionId: ID, number: 2, answer: ANSWER });

    assert.deepEqual(interview, {
      status: "question",
      track: "data_engineer",
      question: { number: 3, total: 3, part: 1, quotedCode: "trecho 3", text: "Pergunta 3?" },
    });
    assert.equal(calls.length, 1);
    const respond = at(calls, 0);
    assert.equal(respond.method, "POST");
    assert.equal(respond.url, `${API}/api/v1/interview/respond`);
    assert.deepEqual(body(respond), { assessment_id: ID, turn: 2, answer: ANSWER });
    assert.equal(respond.headers.get("cookie"), SESSION);
  });

  it("returns finished after the last answer", async () => {
    const after = view({ turns: [turn(1, "a"), turn(2, ANSWER)], interview_finished: true });
    script = [{ status: 200, body: step(after) }];
    assert.deepEqual(await api().assessment.answerQuestion({ sessionId: ID, number: 2, answer: ANSWER }), {
      status: "finished",
      track: "data_engineer",
    });
  });

  it("keeps FastAPI's refusal of a turn that is not open a CONFLICT, which the screen reloads on", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { details: { reason: "not_the_open_turn" } }) }];
    await rejectsWith(
      api().assessment.answerQuestion({ sessionId: ID, number: 1, answer: ANSWER }),
      "CONFLICT",
      "ASSESSMENT_STEP_CONFLICT",
    );
  });

  it("keeps an answer after the end FastAPI's INTERVIEW_OVER", async () => {
    script = [{ status: 409, body: errorBody("INTERVIEW_OVER") }];
    await rejectsWith(api().assessment.answerQuestion({ sessionId: ID, number: 3, answer: ANSWER }), "CONFLICT", "INTERVIEW_OVER");
    assert.deepEqual(body(at(calls, 0)), { assessment_id: ID, turn: 3, answer: ANSWER });
  });

  it("keeps a 503 an error: the answer may be stored, and the next read says waiting", async () => {
    script = [{ status: 503, body: errorBody("SERVICE_UNAVAILABLE") }];
    await rejectsWith(
      api().assessment.answerQuestion({ sessionId: ID, number: 2, answer: ANSWER }),
      "SERVICE_UNAVAILABLE",
      "SERVICE_UNAVAILABLE",
    );
  });

  it("refuses a blank answer or a number outside the interview without calling FastAPI", async () => {
    await rejectsWith(api().assessment.answerQuestion({ sessionId: ID, number: 2, answer: "   " }), "BAD_REQUEST");
    await rejectsWith(api().assessment.answerQuestion({ sessionId: ID, number: 0, answer: ANSWER }), "BAD_REQUEST");
    assert.equal(calls.length, 0);
  });
});

describe("assessment.askQuestion", () => {
  it("asks FastAPI for the missing question and returns it", async () => {
    script = [{ status: 200, body: step(view()) }];
    const interview = await api().assessment.askQuestion({ sessionId: ID });
    assert.deepEqual(interview, {
      status: "question",
      track: "data_engineer",
      question: { number: 2, total: 3, part: 1, quotedCode: "trecho 2", text: "Pergunta 2?" },
    });
    assert.equal(at(calls, 0).url, `${API}/api/v1/interview/question`);
    assert.deepEqual(body(at(calls, 0)), { assessment_id: ID });
  });

  it("keeps a step still running and a missing solution as FastAPI's conflict", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "step_running" }) }];
    await rejectsWith(api().assessment.askQuestion({ sessionId: ID }), "CONFLICT", "ASSESSMENT_STEP_CONFLICT");
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "not_submitted" }) }];
    await rejectsWith(api().assessment.askQuestion({ sessionId: ID }), "CONFLICT", "ASSESSMENT_STEP_CONFLICT");
  });
});

describe("assessment.startAssessment", () => {
  it("starts an assessment on the track and returns only its id", async () => {
    script = [{ status: 201, body: { id: ID, track: "data_engineer", status: "in_progress", parts: [] } }];
    assert.deepEqual(await api().assessment.startAssessment({ track: "data_engineer" }), { status: "started", assessmentId: ID });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/challenge/generate`);
    assert.deepEqual(body(call), { track: "data_engineer" });
  });

  it("answers the assessment already open as an outcome, to go to it (BR-014)", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_IN_PROGRESS", { assessment_id: OTHER_ID }) }];
    assert.deepEqual(await api().assessment.startAssessment({ track: "data_engineer" }), { status: "in_progress", assessmentId: OTHER_ID });
  });

  it("answers the track's waiting period as an outcome with when it opens (BR-014)", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_WAITING_PERIOD", { opens_at: "2026-12-25T10:00:00.123456+00:00" }) }];
    assert.deepEqual(await api().assessment.startAssessment({ track: "data_engineer" }), {
      status: "waiting_period",
      opensAt: "2026-12-25T10:00:00.123456+00:00",
    });
  });

  it("refuses a refusal whose detail is outside the contract as a bad gateway", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_IN_PROGRESS", { assessment_id: "not-a-uuid" }) }];
    await rejectsWith(api().assessment.startAssessment({ track: "data_engineer" }), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
  });

  for (const [status, apiCode, code] of [
    [422, "CHALLENGE_TRACK_UNAVAILABLE", "UNPROCESSABLE_CONTENT"],
    [429, "TOO_MANY_ATTEMPTS", "TOO_MANY_REQUESTS"],
    [503, "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE"],
  ] as const) {
    it(`keeps ${apiCode} an error`, async () => {
      script = [{ status, body: errorBody(apiCode) }];
      await rejectsWith(api().assessment.startAssessment({ track: "ai_engineer" }), code, apiCode);
    });
  }
});

describe("assessment.abandonAssessment", () => {
  it("abandons the session's own assessment", async () => {
    script = [{ status: 200, body: { id: ID, status: "abandoned", ended_at: "2026-12-11T10:20:00Z" } }];
    assert.deepEqual(await api().assessment.abandonAssessment({ sessionId: ID }), { status: "abandoned" });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}/abandon`);
    assert.equal(call.body, null);
  });

  it("answers an assessment that already ended as a conflict outcome: it keeps its result", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_FINISHED") }];
    assert.deepEqual(await api().assessment.abandonAssessment({ sessionId: ID }), { status: "conflict", reason: "finished" });
  });

  it("keeps any other conflict an error", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "step_running" }) }];
    await rejectsWith(api().assessment.abandonAssessment({ sessionId: ID }), "CONFLICT", "ASSESSMENT_STEP_CONFLICT");
  });

  it("refuses a status other than abandoned as a bad gateway", async () => {
    script = [{ status: 200, body: { id: ID, status: "in_progress" } }];
    await rejectsWith(api().assessment.abandonAssessment({ sessionId: ID }), "BAD_GATEWAY");
  });

  it("keeps FastAPI's 404", async () => {
    script = [{ status: 404, body: errorBody("NOT_FOUND") }];
    await rejectsWith(api().assessment.abandonAssessment({ sessionId: OTHER_ID }), "NOT_FOUND", "NOT_FOUND");
  });
});
