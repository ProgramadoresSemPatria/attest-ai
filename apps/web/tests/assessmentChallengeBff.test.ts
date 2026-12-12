// The challenge screen's BFF (`getChallenge`, `submitSolution`) run through the real tRPC router with `fetch`
// replaced by a scripted FastAPI. Every answer is a synthetic fixture shaped like `docs/assessment-api.md`;
// no FastAPI, database or browser is involved.
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

import { at } from "./support/at";

const API = "http://fastapi.test";
const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";
const SOLUTIONS = ["SELECT 1;", "SELECT customer_id FROM orders;"];

const ORDERS = {
  name: "orders",
  columns: [
    { name: "order_id", sqlType: "INTEGER" },
    { name: "placed_on", sqlType: "DATE" },
  ],
  rows: [
    ["1", "2026-01-31"],
    ["2", null],
  ],
};

function part(number: number, extra: Record<string, unknown> = {}) {
  return {
    kind: "sql",
    statement: `Enunciado ${number}.`,
    starterCode: `-- parte ${number}\nSELECT * FROM orders;`,
    tables: [ORDERS],
    ...extra,
  };
}

const SUBMISSION = {
  testsPassed: 3,
  testsTotal: 5,
  executions: 1,
  parts: [{ part: 1, testsPassed: 3, testsTotal: 5, stopped: null, result: null }],
  submittedAt: "2026-12-11T10:05:00Z",
};

function view(overrides: Record<string, unknown> = {}) {
  return {
    assessmentId: ID,
    track: "data_engineer",
    status: "in_progress",
    createdAt: "2026-12-11T10:00:00Z",
    endedAt: null,
    challenge: { seed: 7, scenario: "Uma loja online.", parts: [part(1), part(2)] },
    submission: null,
    turns: [],
    interviewFinished: false,
    report: null,
    feedback: null,
    ...overrides,
  };
}

const FIRST_TURN = {
  turn: 1,
  question: "Por que esse filtro?",
  citation: { part: 1, lineStart: 1, lineEnd: 1, documentLineStart: 2, documentLineEnd: 2, snippet: "SELECT 1;" },
  answer: null,
};

function step() {
  const assessment = view({ submission: SUBMISSION, turns: [FIRST_TURN] });
  return { assessment, question: FIRST_TURN, interviewFinished: false };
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

const getChallenge = () => api().assessment.getChallenge({ sessionId: ID });
const submit = (solutions: string[] = SOLUTIONS) => api().assessment.submitSolution({ sessionId: ID, solutions });

describe("assessment.getChallenge", () => {
  it("reads the session's own assessment and returns the scenario and every part, numbered in order", async () => {
    script = [{ status: 200, body: view() }];
    const challenge = await getChallenge();
    const table = {
      name: "orders",
      columns: [
        { name: "order_id", type: "INTEGER" },
        { name: "placed_on", type: "DATE" },
      ],
      previewRows: [
        ["1", "2026-01-31"],
        ["2", null],
      ],
    };
    assert.deepEqual(challenge, {
      status: "open",
      id: ID,
      track: "data_engineer",
      scenario: "Uma loja online.",
      parts: [
        { number: 1, statement: "Enunciado 1.", starterCode: "-- parte 1\nSELECT * FROM orders;", tables: [table] },
        { number: 2, statement: "Enunciado 2.", starterCode: "-- parte 2\nSELECT * FROM orders;", tables: [table] },
      ],
    });
    const call = at(calls, 0);
    assert.equal(call.method, "GET");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}`);
    assert.equal(call.headers.get("cookie"), SESSION);
  });

  it("sends a submitted assessment to the interview, with no challenge content", async () => {
    script = [{ status: 200, body: view({ submission: SUBMISSION }) }];
    assert.deepEqual(await getChallenge(), { status: "submitted", id: ID, track: "data_engineer" });
  });

  for (const status of ["abandoned", "passed", "not_passed"]) {
    it(`sends an assessment that ended (${status}) to the results`, async () => {
      script = [{ status: 200, body: view({ status, endedAt: "2026-12-11T11:00:00Z" }) }];
      assert.deepEqual(await getChallenge(), { status: "ended", id: ID, track: "data_engineer" });
    });
  }

  const outsideTheContract: Array<[string, Record<string, unknown>]> = [
    ["an expected solution on a part", { parts: [part(1, { expectedSolution: "SELECT answer;" }), part(2)] }],
    ["hidden datasets on a part", { parts: [part(1), part(2, { hiddenDatasets: [] })] }],
    ["prepared questions on the challenge", { parts: [part(1)], preparedQuestions: ["?"] }],
    ["a TypeScript part", { parts: [{ kind: "typescript", statement: "x", starterCode: "", files: [], visibleTests: [] }] }],
    ["no part", { parts: [] }],
    ["a row longer than its columns", { parts: [part(1, { tables: [{ ...ORDERS, rows: [["1", "2", "3"]] }] })] }],
    ["a number cell", { parts: [part(1, { tables: [{ ...ORDERS, rows: [[1, null]] }] })] }],
    ["a table with no column", { parts: [part(1, { tables: [{ ...ORDERS, columns: [], rows: [] }] })] }],
  ];
  for (const [what, challenge] of outsideTheContract) {
    it(`refuses a challenge with ${what} as a bad response, never forwarded (BR-002)`, async () => {
      script = [{ status: 200, body: view({ challenge: { seed: 7, scenario: "Uma loja.", ...challenge } }) }];
      await rejectsWith(getChallenge(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
    });
  }

  it("passes another account's or an unknown assessment on as not found (404)", async () => {
    script = [{ status: 404, body: errorBody("NOT_FOUND") }];
    await rejectsWith(getChallenge(), "NOT_FOUND", "NOT_FOUND");
  });

  it("refuses an id that is not a UUID before asking FastAPI", async () => {
    await rejectsWith(api().assessment.getChallenge({ sessionId: "1 OR 1=1" }), "BAD_REQUEST");
    assert.equal(calls.length, 0);
  });

  it("refuses a request without a session before asking FastAPI", async () => {
    await rejectsWith(api(null).assessment.getChallenge({ sessionId: ID }), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });
});

describe("assessment.submitSolution", () => {
  it("sends every part's query in part order, and only that, and answers submitted", async () => {
    script = [{ status: 200, body: step() }];
    assert.deepEqual(await submit(), { status: "submitted" });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/challenge/submit`);
    assert.deepEqual(JSON.parse(call.body ?? "null"), { assessmentId: ID, solutions: SOLUTIONS });
  });

  for (const [reason, status] of [
    ["already_submitted", "already_submitted"],
    ["finished", "finished"],
    ["step_running", "running"],
  ] as const) {
    it(`answers FastAPI's ${reason} conflict as the ${status} outcome`, async () => {
      script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason }) }];
      assert.deepEqual(await submit(), { status });
    });
  }

  it("refuses a step conflict with a reason it does not know as a bad response", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "something_new" }) }];
    await rejectsWith(submit(), "BAD_GATEWAY");
  });

  it("answers submitted after a 503 when FastAPI stored the solutions (the first question is missing)", async () => {
    script = [
      { status: 503, body: errorBody("SERVICE_UNAVAILABLE") },
      { status: 200, body: view({ submission: SUBMISSION }) },
    ];
    assert.deepEqual(await submit(), { status: "submitted" });
    assert.equal(at(calls, 1).method, "GET");
  });

  it("keeps a 503 an error when nothing was stored, to send again", async () => {
    script = [
      { status: 503, body: errorBody("SERVICE_UNAVAILABLE") },
      { status: 200, body: view() },
    ];
    await rejectsWith(submit(), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });

  it("keeps a 503 an error when the check read fails too", async () => {
    script = [
      { status: 503, body: errorBody("SERVICE_UNAVAILABLE") },
      { status: 503, body: errorBody("SERVICE_UNAVAILABLE") },
    ];
    await rejectsWith(submit(), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });

  for (const [status, code, trpcCode] of [
    [422, "VALIDATION_ERROR", "UNPROCESSABLE_CONTENT"],
    [429, "TOO_MANY_ATTEMPTS", "TOO_MANY_REQUESTS"],
    [404, "NOT_FOUND", "NOT_FOUND"],
    [500, "INTERNAL_ERROR", "INTERNAL_SERVER_ERROR"],
  ] as const) {
    it(`keeps ${status} ${code} an error, never an outcome`, async () => {
      script = [{ status, body: errorBody(code) }];
      await rejectsWith(submit(), trpcCode, code);
      assert.equal(calls.length, 1);
    });
  }

  for (const [what, solutions] of [
    ["no solution", []],
    ["a blank solution", ["SELECT 1;", "  \n"]],
    ["a solution over 20 000 characters", ["x".repeat(20_001)]],
    ["more than five solutions", Array.from({ length: 6 }, () => "SELECT 1;")],
  ] as const) {
    it(`refuses ${what} before asking FastAPI`, async () => {
      await rejectsWith(submit([...solutions]), "BAD_REQUEST");
      assert.equal(calls.length, 0);
    });
  }

  it("never sends a score, a result or a test count the browser claims (BR-004)", async () => {
    script = [{ status: 200, body: step() }];
    const claimed = { sessionId: ID, solutions: SOLUTIONS, testsPassed: 5, score: 100 } as never;
    await api().assessment.submitSolution(claimed);
    assert.deepEqual(Object.keys(JSON.parse(at(calls, 0).body ?? "null") as object).sort(), ["assessmentId", "solutions"]);
  });
});
