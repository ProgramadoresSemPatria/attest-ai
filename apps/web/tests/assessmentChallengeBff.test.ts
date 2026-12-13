// The challenge screen's BFF (`getChallenge`, `submitSolution`, `runPart`) run through the real tRPC router
// with `fetch` replaced by a scripted FastAPI. Every answer is a synthetic fixture shaped like
// `docs/assessment-api.md` (snake_case); no FastAPI, database or browser is involved.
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
const DEADLINE = "2026-12-11T11:00:00Z";

const ORDERS = {
  name: "orders",
  columns: [
    { name: "order_id", sql_type: "INTEGER" },
    { name: "placed_on", sql_type: "DATE" },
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
    starter_code: `-- parte ${number}\nSELECT * FROM orders;`,
    tables: [ORDERS],
    ...extra,
  };
}

function codePart(kind: "typescript" | "python", extra: Record<string, unknown> = {}) {
  return {
    kind,
    statement: "Implemente a função.",
    starter_code: "export function total() {}",
    files: [{ path: "src/orders.ts", content: "export type Order = { id: number };" }],
    visible_tests: [{ path: "tests/total.test.ts", content: "test('total', () => {});" }],
    ...extra,
  };
}

// What the view carries that the challenge screen never needs: it must not reach the browser.
const SUBMISSION = {
  parts: [{ part: 1, code: "SENTINEL-CODE", answered: true, visible_pass: true, visible_error: null, hidden_passed: 3, hidden_total: 5 }],
  executions: 1,
  submitted_at: "2026-12-11T10:05:00Z",
};

function view(overrides: Record<string, unknown> = {}) {
  return {
    id: ID,
    track: "data_engineer",
    status: "in_progress",
    started_at: "2026-12-11T10:00:00Z",
    deadline: DEADLINE,
    ended_at: null,
    scenario: "Uma loja online.",
    parts: [part(1), part(2)],
    submission: null,
    turns: [],
    questions_total: 0,
    interview_finished: false,
    report: null,
    feedback: null,
    ...overrides,
  };
}

const FIRST_TURN = {
  turn: 1,
  part: 1,
  question: "Por que esse filtro?",
  source: "ai",
  citation: { line_start: 1, line_end: 1, snippet: "SELECT 1;" },
  answer: null,
};

function step(overrides: Record<string, unknown> = {}) {
  const assessment = view({ status: "interviewing", submission: SUBMISSION, turns: [FIRST_TURN], questions_total: 3, ...overrides });
  return { assessment, question: assessment.turns.at(-1) ?? null, interview_finished: assessment.interview_finished };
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
const run = (code = "SELECT 1;", part = 1) => api().assessment.runPart({ sessionId: ID, part, code });

describe("assessment.getChallenge", () => {
  it("reads the session's own assessment and returns the deadline, the scenario and every part, numbered in order", async () => {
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
      deadline: DEADLINE,
      scenario: "Uma loja online.",
      parts: [
        { kind: "sql", number: 1, statement: "Enunciado 1.", starterCode: "-- parte 1\nSELECT * FROM orders;", tables: [table] },
        { kind: "sql", number: 2, statement: "Enunciado 2.", starterCode: "-- parte 2\nSELECT * FROM orders;", tables: [table] },
      ],
    });
    const call = at(calls, 0);
    assert.equal(call.method, "GET");
    assert.equal(call.url, `${API}/api/v1/assessment/${ID}`);
    assert.equal(call.headers.get("cookie"), SESSION);
  });

  for (const kind of ["typescript", "python"] as const) {
    it(`returns a ${kind} part with its read-only files and visible tests`, async () => {
      script = [{ status: 200, body: view({ track: "full_stack_engineer", parts: [codePart(kind)] }) }];
      const challenge = await getChallenge();
      assert.ok(challenge.status === "open");
      assert.deepEqual(challenge.parts, [
        {
          kind,
          number: 1,
          statement: "Implemente a função.",
          starterCode: "export function total() {}",
          files: [{ path: "src/orders.ts", content: "export type Order = { id: number };" }],
          visibleTests: [{ path: "tests/total.test.ts", content: "test('total', () => {});" }],
        },
      ]);
    });
  }

  it("passes a missing deadline on as none", async () => {
    script = [{ status: 200, body: view({ deadline: null }) }];
    const challenge = await getChallenge();
    assert.ok(challenge.status === "open");
    assert.equal(challenge.deadline, null);
  });

  it("says generating while FastAPI is still writing the challenge", async () => {
    script = [{ status: 200, body: view({ status: "generating", scenario: null, parts: [] }) }];
    assert.deepEqual(await getChallenge(), { status: "generating", id: ID, track: "data_engineer" });
  });

  for (const status of ["submitted", "interviewing"]) {
    it(`sends a ${status} assessment to the interview, with no challenge content`, async () => {
      script = [{ status: 200, body: view({ status, submission: SUBMISSION }) }];
      const challenge = await getChallenge();
      assert.deepEqual(challenge, { status: "submitted", id: ID, track: "data_engineer" });
      assert.ok(!JSON.stringify(challenge).includes("SENTINEL"));
    });
  }

  for (const status of ["pending", "abandoned", "passed", "not_passed"]) {
    it(`sends a ${status} assessment to the results`, async () => {
      script = [{ status: 200, body: view({ status, ended_at: status === "pending" ? null : "2026-12-11T11:00:00Z" }) }];
      assert.deepEqual(await getChallenge(), { status: "ended", id: ID, track: "data_engineer" });
    });
  }

  const outsideTheContract: Array<[string, Record<string, unknown>]> = [
    ["an expected solution on a part", { parts: [part(1, { expected_solution: "SELECT answer;" }), part(2)] }],
    ["hidden datasets on a part", { parts: [part(1), part(2, { hidden_datasets: [] })] }],
    ["prepared questions on a part", { parts: [part(1, { prepared_questions: ["?"] })] }],
    ["hidden tests on a code part", { parts: [codePart("python", { hidden_tests: [] })] }],
    ["an unknown part kind", { parts: [{ ...part(1), kind: "rust" }] }],
    ["no part while open", { parts: [] }],
    ["no scenario while open", { scenario: null }],
    ["a fourth part", { parts: [part(1), part(2), part(3), part(4)] }],
    ["a row longer than its columns", { parts: [part(1, { tables: [{ ...ORDERS, rows: [["1", "2", "3"]] }] })] }],
    ["a number cell", { parts: [part(1, { tables: [{ ...ORDERS, rows: [[1, null]] }] })] }],
    ["a table with no column", { parts: [part(1, { tables: [{ ...ORDERS, columns: [], rows: [] }] })] }],
    ["a status outside the eight", { status: "graded" }],
  ];
  for (const [what, overrides] of outsideTheContract) {
    it(`refuses a challenge with ${what} as a bad response, never forwarded (BR-002)`, async () => {
      script = [{ status: 200, body: view(overrides) }];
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
  it("sends every part's code in part order, and only that, and answers submitted", async () => {
    script = [{ status: 200, body: step() }];
    assert.deepEqual(await submit(), { status: "submitted" });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/challenge/submit`);
    assert.deepEqual(JSON.parse(call.body ?? "null"), { assessment_id: ID, parts: SOLUTIONS });
  });

  it("sends a blank part as it is: FastAPI counts it unanswered", async () => {
    script = [{ status: 200, body: step() }];
    assert.deepEqual(await submit(["SELECT 1;", "  \n"]), { status: "submitted" });
    assert.deepEqual(JSON.parse(at(calls, 0).body ?? "null"), { assessment_id: ID, parts: ["SELECT 1;", "  \n"] });
  });

  it("forwards valid challenge telemetry to FastAPI (BR-005)", async () => {
    script = [{ status: 200, body: step() }];
    const telemetry = {
      paste_count: 2,
      pasted_snippets: ["SELECT 1", "ORDER BY id"],
      tab_switches: 1,
      time_spent_seconds: 120,
    };
    assert.deepEqual(
      await api().assessment.submitSolution({ sessionId: ID, solutions: SOLUTIONS, telemetry }),
      { status: "submitted" },
    );
    assert.deepEqual(JSON.parse(at(calls, 0).body ?? "null"), {
      assessment_id: ID,
      parts: SOLUTIONS,
      telemetry,
    });
  });

  it("drops malformed telemetry without blocking the submission (BR-005)", async () => {
    script = [{ status: 200, body: step() }];
    const invalidTelemetry = {
      paste_count: -5,
      pasted_snippets: Array.from({ length: 25 }, () => "x".repeat(2500)),
      tab_switches: "bad",
      time_spent_seconds: 999999999,
      extra: true,
    };
    assert.deepEqual(
      await api().assessment.submitSolution({
        sessionId: ID,
        solutions: SOLUTIONS,
        telemetry: invalidTelemetry as never,
      }),
      { status: "submitted" },
    );
    assert.deepEqual(JSON.parse(at(calls, 0).body ?? "null"), {
      assessment_id: ID,
      parts: SOLUTIONS,
    });
  });

  it("answers finished when the submission ended the assessment (no part answered: not passed, no interview)", async () => {
    script = [
      {
        status: 200,
        body: step({ status: "not_passed", ended_at: "2026-12-11T10:05:00Z", turns: [], questions_total: 0, interview_finished: true }),
      },
    ];
    assert.deepEqual(await submit(["", ""]), { status: "finished" });
  });

  it("answers FastAPI's ASSESSMENT_FINISHED (past the deadline and its grace, or ended) as finished", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_FINISHED") }];
    assert.deepEqual(await submit(), { status: "finished" });
  });

  for (const [reason, status] of [
    ["already_submitted", "already_submitted"],
    ["step_running", "running"],
  ] as const) {
    it(`answers FastAPI's ${reason} conflict as the ${status} outcome`, async () => {
      script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason }) }];
      assert.deepEqual(await submit(), { status });
    });
  }

  it("refuses a step conflict with a reason it does not know as a bad response", async () => {
    script = [{ status: 409, body: errorBody("ASSESSMENT_STEP_CONFLICT", { reason: "finished" }) }];
    await rejectsWith(submit(), "BAD_GATEWAY");
  });

  it("answers submitted after a 503 when FastAPI stored the codes (the first question is missing)", async () => {
    script = [
      { status: 503, body: errorBody("SERVICE_UNAVAILABLE") },
      { status: 200, body: view({ status: "submitted", submission: SUBMISSION, questions_total: 3 }) },
    ];
    assert.deepEqual(await submit(), { status: "submitted" });
    assert.equal(at(calls, 1).method, "GET");
  });

  it("keeps a 503 an error when nothing was stored (executor busy, a broken part), to send again", async () => {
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
    ["no code", []],
    ["a code over 300 000 characters", ["x".repeat(300_001)]],
    ["more than five codes", Array.from({ length: 6 }, () => "SELECT 1;")],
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
    assert.deepEqual(Object.keys(JSON.parse(at(calls, 0).body ?? "null") as object).sort(), ["assessment_id", "parts"]);
  });
});

describe("assessment.runPart", () => {
  it("runs one part on its visible data and returns what the visible checks showed", async () => {
    script = [{ status: 200, body: { visible_pass: true, error: null, rows: [[1, "a", null, true]], truncated: false } }];
    assert.deepEqual(await run("SELECT 1;", 2), { visiblePass: true, error: null, rows: [[1, "a", null, true]], truncated: false });
    const call = at(calls, 0);
    assert.equal(call.method, "POST");
    assert.equal(call.url, `${API}/api/v1/challenge/execute`);
    assert.deepEqual(JSON.parse(call.body ?? "null"), { assessment_id: ID, part: 2, code: "SELECT 1;" });
    assert.equal(call.headers.get("cookie"), SESSION);
  });

  it("passes the error and the truncation on", async () => {
    script = [{ status: 200, body: { visible_pass: false, error: "Binder Error: column x", rows: null, truncated: false } }];
    assert.deepEqual(await run(), { visiblePass: false, error: "Binder Error: column x", rows: null, truncated: false });
  });

  for (const [what, answer] of [
    ["a hidden test count", { visible_pass: true, error: null, rows: null, truncated: false, hidden_passed: 3 }],
    ["more than 100 rows", { visible_pass: true, error: null, rows: Array.from({ length: 101 }, () => [1]), truncated: true }],
    ["a cell that is an object", { visible_pass: true, error: null, rows: [[{ x: 1 }]], truncated: false }],
  ] as const) {
    it(`refuses an answer with ${what} as a bad response`, async () => {
      script = [{ status: 200, body: answer }];
      await rejectsWith(run(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
    });
  }

  for (const [status, code, trpcCode] of [
    [429, "TOO_MANY_ATTEMPTS", "TOO_MANY_REQUESTS"],
    [409, "ASSESSMENT_FINISHED", "CONFLICT"],
    [503, "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE"],
    [404, "NOT_FOUND", "NOT_FOUND"],
  ] as const) {
    it(`keeps ${status} ${code} an error with its code`, async () => {
      script = [{ status, body: errorBody(code) }];
      await rejectsWith(run(), trpcCode, code);
    });
  }

  for (const [what, input] of [
    ["part 0", { sessionId: ID, part: 0, code: "SELECT 1;" }],
    ["part 4", { sessionId: ID, part: 4, code: "SELECT 1;" }],
    ["a code over 300 000 characters", { sessionId: ID, part: 1, code: "x".repeat(300_001) }],
  ] as const) {
    it(`refuses ${what} before asking FastAPI`, async () => {
      await rejectsWith(api().assessment.runPart(input), "BAD_REQUEST");
      assert.equal(calls.length, 0);
    });
  }

  it("refuses without a session before asking FastAPI", async () => {
    await rejectsWith(api(null).assessment.runPart({ sessionId: ID, part: 1, code: "SELECT 1;" }), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });
});
