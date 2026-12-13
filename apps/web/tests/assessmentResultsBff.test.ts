// The BFF side of the results page, run through the real tRPC router with `fetch` replaced by a scripted
// FastAPI. Every answer is a synthetic fixture shaped like the assessment contract (`docs/assessment-api.md`);
// no FastAPI, Redis or browser is involved (`assessmentResultsApi.integration.test.ts` runs the real one).
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

import { at } from "./support/at";

const API = "http://fastapi.test";
const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";

// FastAPI answers snake_case; the browser gets camelCase.
const REPORT_WIRE = { technical_score: 81, reasoning_score: 74, independence_score: 90, final_score: 81, passed: true };
const REPORT = { technicalScore: 81, reasoningScore: 74, independenceScore: 90, finalScore: 81, passed: true };
const FEEDBACK = {
  strengths: [{ text: "Usou ROW_NUMBER corretamente.", evidence: "linha 4" }],
  mistakes: [],
  improvements: [{ text: "Trate empates de data.", evidence: "resposta 2" }],
  recommendations: ["Funções de janela"],
};

// Values the assessment view carries that the results page never needs: they must not reach the browser.
const PRIVATE = {
  deadline: "2026-12-11T11:00:00Z",
  scenario: "SENTINEL-SCENARIO",
  parts: [{ statement: "SENTINEL-STATEMENT" }],
  submission: {
    parts: [{ part: 1, code: "SENTINEL-CODE", answered: true, visible_pass: true, visible_error: null, hidden_passed: 3, hidden_total: 5 }],
    executions: 2,
    submitted_at: "2026-12-11T10:05:00Z",
  },
  turns: [
    {
      turn: 1,
      part: 1,
      question: "SENTINEL-QUESTION",
      source: "ai",
      citation: { line_start: 1, line_end: 2, snippet: "SENTINEL-SNIPPET" },
      answer: "SENTINEL-ANSWER",
    },
  ],
  questions_total: 2,
};

function view(overrides: Record<string, unknown> = {}) {
  return {
    id: ID,
    track: "data_engineer",
    status: "passed",
    started_at: "2026-12-11T10:00:00.123456Z",
    ended_at: "2026-12-11T10:20:00Z",
    not_passed_reasons: [],
    interview_finished: true,
    report: REPORT_WIRE,
    feedback: FEEDBACK,
    ...PRIVATE,
    ...overrides,
  };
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

describe("assessment.getResults", () => {
  it("reads the candidate's own assessment with the session and returns only the results fields", async () => {
    script = [{ status: 200, body: view() }];
    const results = await api().assessment.getResults({ sessionId: ID });

    assert.deepEqual(results, {
      assessmentId: ID,
      track: "data_engineer",
      status: "passed",
      createdAt: "2026-12-11T10:00:00.123456Z",
      notPassedReasons: [],
      interviewFinished: true,
      report: REPORT,
      feedback: FEEDBACK,
    });
    const call = at(calls, 0);
    assert.equal(call.method, "GET");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}`);
    assert.equal(call.headers.get("cookie"), SESSION);
    assert.ok(!JSON.stringify(results).includes("SENTINEL"), "challenge, submission or turns reached the browser");
  });

  it("passes null report and feedback through, for an assessment that has neither yet", async () => {
    script = [{ status: 200, body: view({ status: "interviewing", report: null, feedback: null, interview_finished: false }) }];
    const results = await api().assessment.getResults({ sessionId: ID });
    assert.equal(results.report, null);
    assert.equal(results.feedback, null);
    assert.equal(results.interviewFinished, false);
  });

  for (const status of ["generating", "in_progress", "submitted", "interviewing", "pending", "passed", "not_passed", "abandoned"]) {
    it(`keeps FastAPI's status ${status} as stored`, async () => {
      script = [{ status: 200, body: view({ status }) }];
      assert.equal((await api().assessment.getResults({ sessionId: ID })).status, status);
    });
  }

  it("hands over why it was not passed, as FastAPI says it (BR-015)", async () => {
    script = [{ status: 200, body: view({ status: "not_passed", not_passed_reasons: ["few_solved_parts", "low_reasoning"] }) }];
    const results = await api().assessment.getResults({ sessionId: ID });
    assert.deepEqual(results.notPassedReasons, ["few_solved_parts", "low_reasoning"]);
  });

  it("refuses without a session cookie, before calling FastAPI", async () => {
    await rejectsWith(api(null).assessment.getResults({ sessionId: ID }), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  it("refuses an id that is not a UUID, before calling FastAPI", async () => {
    await rejectsWith(api().assessment.getResults({ sessionId: "../certificate/x" }), "BAD_REQUEST");
    assert.equal(calls.length, 0);
  });

  it("answers NOT_FOUND for an unknown or another account's assessment", async () => {
    script = [{ status: 404, body: errorBody("NOT_FOUND") }];
    await rejectsWith(api().assessment.getResults({ sessionId: ID }), "NOT_FOUND", "NOT_FOUND");
  });

  for (const [label, body] of [
    ["an unknown reason", view({ status: "not_passed", not_passed_reasons: ["bad_luck"] })],
    ["an unknown status", view({ status: "finished" })],
    ["a score above 100", view({ report: { ...REPORT_WIRE, technical_score: 101 } })],
    ["an extra report field", view({ report: { ...REPORT_WIRE, weights: [30, 45, 25] } })],
    ["a report missing the pass", view({ report: { ...REPORT_WIRE, passed: undefined } })],
    ["a feedback point with an extra field", view({ feedback: { ...FEEDBACK, mistakes: [{ text: "x", evidence: "y", answerKey: "z" }] } })],
    ["a missing interview_finished", { ...view(), interview_finished: undefined }],
  ] as const) {
    it(`answers BAD_GATEWAY for ${label}, never a partial result`, async () => {
      script = [{ status: 200, body }];
      await rejectsWith(api().assessment.getResults({ sessionId: ID }), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
    });
  }
});

describe("assessment.requestReport", () => {
  it("posts to the assessment's report route with no body and returns FastAPI's grade", async () => {
    script = [{ status: 200, body: REPORT_WIRE }];
    assert.deepEqual(await api().assessment.requestReport({ sessionId: ID }), { status: "ready", report: REPORT });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}/report`);
    assert.equal(call.body, null);
    assert.equal(call.headers.get("origin"), "https://attest.example");
  });

  for (const reason of ["interview_not_finished", "report_missing", "step_running"] as const) {
    it(`returns the step conflict ${reason} as an outcome`, async () => {
      script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason }) }];
      assert.deepEqual(await api().assessment.requestReport({ sessionId: ID }), { status: "conflict", reason });
    });
  }

  it("answers BAD_GATEWAY for a step conflict reason the report does not document", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "finished" }) }];
    await rejectsWith(api().assessment.requestReport({ sessionId: ID }), "BAD_GATEWAY");
  });

  it("keeps no AI provider answering as a SERVICE_UNAVAILABLE error, never a report", async () => {
    script = [{ status: 503, body: errorBody("SERVICE_UNAVAILABLE") }];
    await rejectsWith(api().assessment.requestReport({ sessionId: ID }), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });

  it("keeps another 409 an error", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_IN_PROGRESS") }];
    await rejectsWith(api().assessment.requestReport({ sessionId: ID }), "CONFLICT", "ASSESSMENT_IN_PROGRESS");
  });

  it("answers BAD_GATEWAY for scores outside 0 to 100", async () => {
    script = [{ status: 200, body: { ...REPORT_WIRE, reasoning_score: -1 } }];
    await rejectsWith(api().assessment.requestReport({ sessionId: ID }), "BAD_GATEWAY");
  });
});

describe("assessment.requestFeedback", () => {
  it("posts to the assessment's feedback route with no body and returns FastAPI's feedback", async () => {
    script = [{ status: 200, body: FEEDBACK }];
    assert.deepEqual(await api().assessment.requestFeedback({ sessionId: ID }), { status: "ready", feedback: FEEDBACK });
    const call = at(calls, 0);
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}/feedback`);
    assert.equal(call.body, null);
  });

  for (const reason of ["report_missing", "finished", "step_running"] as const) {
    it(`returns the step conflict ${reason} as an outcome`, async () => {
      script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason }) }];
      assert.deepEqual(await api().assessment.requestFeedback({ sessionId: ID }), { status: "conflict", reason });
    });
  }

  it("answers BAD_GATEWAY for feedback outside the four parts", async () => {
    script = [{ status: 200, body: { ...FEEDBACK, expectedSolution: "SELECT 1" } }];
    await rejectsWith(api().assessment.requestFeedback({ sessionId: ID }), "BAD_GATEWAY");
  });

  it("keeps a timeout or outage an error", async () => {
    script = [{ status: 503, body: errorBody("SERVICE_UNAVAILABLE") }];
    await rejectsWith(api().assessment.requestFeedback({ sessionId: ID }), "SERVICE_UNAVAILABLE");
  });
});
