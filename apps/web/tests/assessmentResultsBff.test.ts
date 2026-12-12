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

const REPORT = { technicalScore: 81, reasoningScore: 74, independenceScore: 90 };
const FEEDBACK = {
  strengths: [{ text: "Usou ROW_NUMBER corretamente.", evidence: "linha 4" }],
  mistakes: [],
  improvements: [{ text: "Trate empates de data.", evidence: "resposta 2" }],
  recommendations: ["Funções de janela"],
};

// Values the assessment view carries that the results page never needs: they must not reach the browser.
const PRIVATE = {
  challenge: { seed: 7, statement: "SENTINEL-STATEMENT", datasetSql: "SENTINEL-DATASET" },
  submission: {
    testsPassed: 3,
    testsTotal: 5,
    executions: 2,
    stopped: null,
    result: null,
    submittedAt: "2026-12-11T10:05:00Z",
  },
  turns: [
    {
      turn: 1,
      question: "SENTINEL-QUESTION",
      citation: { lineStart: 1, lineEnd: 2, snippet: "SENTINEL-SNIPPET" },
      answer: "SENTINEL-ANSWER",
    },
  ],
};

function view(overrides: Record<string, unknown> = {}) {
  return {
    assessmentId: ID,
    track: "data_engineer",
    status: "in_progress",
    createdAt: "2026-12-11T10:00:00.123456Z",
    endedAt: null,
    interviewFinished: true,
    report: REPORT,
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
      status: "in_progress",
      createdAt: "2026-12-11T10:00:00.123456Z",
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
    script = [{ status: 200, body: view({ report: null, feedback: null, interviewFinished: false }) }];
    const results = await api().assessment.getResults({ sessionId: ID });
    assert.equal(results.report, null);
    assert.equal(results.feedback, null);
    assert.equal(results.interviewFinished, false);
  });

  for (const status of ["in_progress", "passed", "not_passed", "abandoned"]) {
    it(`keeps FastAPI's status ${status} as stored`, async () => {
      script = [{ status: 200, body: view({ status }) }];
      assert.equal((await api().assessment.getResults({ sessionId: ID })).status, status);
    });
  }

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
    ["an unknown status", view({ status: "pending" })],
    ["a score above 100", view({ report: { ...REPORT, technicalScore: 101 } })],
    ["an extra report field", view({ report: { ...REPORT, finalScore: 82 } })],
    ["a feedback point with an extra field", view({ feedback: { ...FEEDBACK, mistakes: [{ text: "x", evidence: "y", answerKey: "z" }] } })],
    ["a missing interviewFinished", { ...view(), interviewFinished: undefined }],
  ] as const) {
    it(`answers BAD_GATEWAY for ${label}, never a partial result`, async () => {
      script = [{ status: 200, body }];
      await rejectsWith(api().assessment.getResults({ sessionId: ID }), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
    });
  }
});

describe("assessment.requestReport", () => {
  it("posts only the assessment id and returns FastAPI's scores", async () => {
    script = [{ status: 200, body: REPORT }];
    assert.deepEqual(await api().assessment.requestReport({ sessionId: ID }), { status: "ready", report: REPORT });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/assessment/report`);
    assert.deepEqual(JSON.parse(call.body ?? "null"), { assessmentId: ID });
    assert.equal(call.headers.get("origin"), "https://attest.example");
  });

  for (const reason of ["interview_not_finished", "finished", "step_running"] as const) {
    it(`returns the step conflict ${reason} as an outcome`, async () => {
      script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason }) }];
      assert.deepEqual(await api().assessment.requestReport({ sessionId: ID }), { status: "conflict", reason });
    });
  }

  it("answers BAD_GATEWAY for a step conflict reason the report does not document", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "report_missing" }) }];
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
    script = [{ status: 200, body: { ...REPORT, reasoningScore: -1 } }];
    await rejectsWith(api().assessment.requestReport({ sessionId: ID }), "BAD_GATEWAY");
  });
});

describe("assessment.requestFeedback", () => {
  it("posts only the assessment id and returns FastAPI's feedback", async () => {
    script = [{ status: 200, body: FEEDBACK }];
    assert.deepEqual(await api().assessment.requestFeedback({ sessionId: ID }), { status: "ready", feedback: FEEDBACK });
    const call = at(calls, 0);
    assert.equal(call.url, `${API}/api/v1/assessment/feedback`);
    assert.deepEqual(JSON.parse(call.body ?? "null"), { assessmentId: ID });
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
