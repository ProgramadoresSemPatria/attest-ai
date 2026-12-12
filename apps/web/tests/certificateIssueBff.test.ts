// The BFF side of the candidate's name and of certificate issue, run through the real tRPC router with
// `fetch` replaced by a scripted FastAPI. Every answer below is a synthetic fixture shaped like FastAPI's
// documented contract; no FastAPI, Redis or browser is involved.
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError, apiErrorFrom } from "@/server/utils/fastapi/errors";

const API = "http://fastapi.test";
const ASSESSMENT_ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const HASH = "ab".repeat(32);
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";
// Synthetic, and deliberately odd: a trailing space and a combining accent must reach FastAPI untouched.
const NAME = "Ana Exempló ";

const CERTIFICATE = {
  certificateHash: HASH,
  certificate: {
    candidateName: "Ana Exemplo",
    track: "data_engineer",
    issuedAt: "2026-12-11T10:00:00Z",
    technicalScore: 81,
    reasoningScore: 74,
    independenceScore: 90,
  },
};

type Recorded = { url: string; method: string; headers: Headers; body: string | null };
type Scripted = { status: number; body?: unknown; setCookies?: string[] };

let calls: Recorded[] = [];
let script: Scripted[] = [];
let logged: string[] = [];
const originalFetch = globalThis.fetch;
const originalError = console.error;
const originalWarn = console.warn;
const originalLog = console.log;

function answer({ status, body, setCookies = [] }: Scripted): Response {
  const headers = new Headers({ "content-type": "application/json" });
  for (const cookie of setCookies) headers.append("set-cookie", cookie);
  return new Response(body === undefined ? null : JSON.stringify(body), { status, headers });
}

function errorBody(code: string, extra: Record<string, unknown> = {}) {
  return { error: { code, message: "synthetic message", ...extra } };
}

beforeEach(() => {
  calls = [];
  script = [];
  logged = [];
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
    return answer(next);
  };
  const capture = (...args: unknown[]) => {
    logged.push(args.map(String).join(" "));
  };
  console.error = capture;
  console.warn = capture;
  console.log = capture;
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  console.error = originalError;
  console.warn = originalWarn;
  console.log = originalLog;
  delete process.env.API_URL;
});

function caller(cookie: string | null = SESSION) {
  const forwardHeaders = new Headers({ origin: "https://attest.example" });
  if (cookie) forwardHeaders.set("cookie", cookie);
  const ctx = { forwardHeaders, setCookies: [] as string[] };
  return { ctx, api: appRouter.createCaller(ctx) };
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

function assertNameNeverLogged() {
  for (const line of logged) {
    assert.ok(!line.includes("Ana Exemplo"), "a candidate name reached the server log");
    assert.ok(!line.includes("refresh-1") && !line.includes("access-1"), "a token reached the server log");
  }
}

describe("apiErrorFrom", () => {
  it("keeps FastAPI's extra string fields as details", () => {
    const error = apiErrorFrom(409, errorBody("CERTIFICATE_NOT_ELIGIBLE", { reason: "not_passed", count: 3 }));
    assert.equal(error.code, "CERTIFICATE_NOT_ELIGIBLE");
    assert.deepEqual(error.details, { reason: "not_passed" });
  });

  it("falls back to a generic upstream error for an unknown body", () => {
    const error = apiErrorFrom(500, "<html>");
    assert.equal(error.code, "UPSTREAM_ERROR");
    assert.deepEqual(error.details, {});
  });
});

describe("account.getCandidateName", () => {
  it("forwards the session to FastAPI and returns the owner's name", async () => {
    script = [{ status: 200, body: { name: NAME } }];
    const { api } = caller();
    assert.deepEqual(await api.account.getCandidateName(), { name: NAME });
    assert.equal(calls.length, 1);
    assert.equal(calls[0]?.url, `${API}/api/v1/account/name`);
    assert.equal(calls[0]?.method, "GET");
    assert.equal(calls[0]?.headers.get("cookie"), SESSION);
    assert.equal(calls[0]?.body, null);
    assertNameNeverLogged();
  });

  it("returns null when the account has no name yet", async () => {
    script = [{ status: 200, body: { name: null } }];
    assert.deepEqual(await caller().api.account.getCandidateName(), { name: null });
  });

  it("refuses without a session cookie and never calls FastAPI", async () => {
    await rejectsWith(caller(null).api.account.getCandidateName(), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  it("renews an expired access token once, retries with the new cookies and passes them on", async () => {
    script = [
      { status: 401, body: errorBody("UNAUTHENTICATED") },
      { status: 200, body: {}, setCookies: ["attest_access=access-2; Path=/", "attest_refresh=refresh-2; Path=/"] },
      { status: 200, body: { name: NAME } },
    ];
    const { api, ctx } = caller();
    assert.deepEqual(await api.account.getCandidateName(), { name: NAME });
    assert.deepEqual(
      calls.map((call) => `${call.method} ${call.url.slice(API.length)}`),
      ["GET /api/v1/account/name", "POST /api/v1/auth/refresh", "GET /api/v1/account/name"],
    );
    assert.equal(calls[2]?.headers.get("cookie"), "attest_access=access-2; attest_refresh=refresh-2");
    assert.equal(ctx.setCookies.length, 2);
    assertNameNeverLogged();
  });

  it("stays unauthorized when the refresh is refused", async () => {
    script = [
      { status: 401, body: errorBody("UNAUTHENTICATED") },
      { status: 401, body: errorBody("UNAUTHENTICATED") },
    ];
    await rejectsWith(caller().api.account.getCandidateName(), "UNAUTHORIZED", "UNAUTHENTICATED");
    assert.equal(calls.length, 2);
  });

  for (const [what, body] of [
    ["an extra field", { name: NAME, email: "someone@example.test" }],
    ["an empty name", { name: "" }],
    ["a name over 120 code points", { name: "a".repeat(121) }],
    ["a missing name", {}],
  ] as const) {
    it(`refuses ${what} in FastAPI's answer as a bad gateway`, async () => {
      script = [{ status: 200, body }];
      await rejectsWith(caller().api.account.getCandidateName(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
      assertNameNeverLogged();
    });
  }

  it("counts code points, not UTF-16 units", async () => {
    const astral = "\u{1D49C}".repeat(120);
    script = [{ status: 200, body: { name: astral } }];
    assert.deepEqual(await caller().api.account.getCandidateName(), { name: astral });
  });

  it("passes an outage on as an error", async () => {
    script = [{ status: 503, body: errorBody("SERVICE_UNAVAILABLE") }];
    await rejectsWith(caller().api.account.getCandidateName(), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });
});

describe("account.saveCandidateName", () => {
  it("sends the name exactly as typed and returns what FastAPI stored", async () => {
    script = [{ status: 200, body: { name: NAME } }];
    const result = await caller().api.account.saveCandidateName({ name: NAME });
    assert.deepEqual(result, { status: "saved", name: NAME });
    assert.equal(calls[0]?.method, "PUT");
    assert.equal(calls[0]?.url, `${API}/api/v1/account/name`);
    assert.equal(calls[0]?.headers.get("content-type"), "application/json");
    assert.equal(calls[0]?.headers.get("origin"), "https://attest.example");
    assert.deepEqual(JSON.parse(calls[0]?.body ?? ""), { name: NAME });
    assertNameNeverLogged();
  });

  it("returns a refused name's rule as a result, not an error", async () => {
    script = [{ status: 422, body: errorBody("INVALID_CANDIDATE_NAME", { rule: "spacing" }) }];
    assert.deepEqual(await caller().api.account.saveCandidateName({ name: NAME }), {
      status: "refused",
      rule: "spacing",
    });
    assertNameNeverLogged();
  });

  it("treats a rule outside the contract as a bad gateway", async () => {
    script = [{ status: 422, body: errorBody("INVALID_CANDIDATE_NAME", { rule: "made_up" }) }];
    await rejectsWith(caller().api.account.saveCandidateName({ name: NAME }), "BAD_GATEWAY");
  });

  it("keeps FastAPI's body validation error an error", async () => {
    script = [{ status: 422, body: errorBody("VALIDATION_ERROR") }];
    await rejectsWith(
      caller().api.account.saveCandidateName({ name: NAME }),
      "UNPROCESSABLE_CONTENT",
      "VALIDATION_ERROR",
    );
  });

  it("refuses an input over the API's body limit before calling FastAPI", async () => {
    await rejectsWith(caller().api.account.saveCandidateName({ name: "a".repeat(481) }), "BAD_REQUEST");
    assert.equal(calls.length, 0);
  });

  it("refuses without a session cookie and never calls FastAPI", async () => {
    await rejectsWith(caller(null).api.account.saveCandidateName({ name: NAME }), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  it("refuses an answer with an extra field", async () => {
    script = [{ status: 200, body: { name: NAME, accountId: "x" } }];
    await rejectsWith(caller().api.account.saveCandidateName({ name: NAME }), "BAD_GATEWAY");
  });
});

describe("certificate.issueCertificate", () => {
  const issue = (cookie: string | null = SESSION) =>
    caller(cookie).api.certificate.issueCertificate({ assessmentId: ASSESSMENT_ID });

  it("sends only the assessment id and returns a new certificate for 201", async () => {
    script = [{ status: 201, body: CERTIFICATE }];
    assert.deepEqual(await issue(), { status: "issued", certificate: CERTIFICATE });
    assert.equal(calls[0]?.method, "POST");
    assert.equal(calls[0]?.url, `${API}/api/v1/certificate/generate`);
    assert.deepEqual(JSON.parse(calls[0]?.body ?? ""), { assessmentId: ASSESSMENT_ID });
    assertNameNeverLogged();
  });

  it("returns the stored certificate for 200", async () => {
    script = [{ status: 200, body: CERTIFICATE }];
    assert.deepEqual(await issue(), { status: "existing", certificate: CERTIFICATE });
  });

  it("refuses another 2xx status rather than guess", async () => {
    script = [{ status: 202, body: CERTIFICATE }];
    await rejectsWith(issue(), "BAD_GATEWAY");
    assert.ok(logged.some((line) => line.includes("202")));
    assertNameNeverLogged();
  });

  for (const [what, mutate] of [
    ["an extra top-level field", (body: Record<string, unknown>) => ({ ...body, salt: "x" })],
    ["an extra certificate field", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, email: "someone@example.test" },
    })],
    ["an upper-case hash", (body: Record<string, unknown>) => ({ ...body, certificateHash: HASH.toUpperCase() })],
    ["a score over 100", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, technicalScore: 101 },
    })],
    ["a fractional score", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, reasoningScore: 70.5 },
    })],
    ["an unknown track", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, track: "astronaut" },
    })],
    ["a non-UTC date", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, issuedAt: "2026-12-11T10:00:00+01:00" },
    })],
    ["an impossible date", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, issuedAt: "2026-02-30T10:00:00Z" },
    })],
    ["a control character in the name", (body: Record<string, unknown>) => ({
      ...body,
      certificate: { ...CERTIFICATE.certificate, candidateName: "Ana\u0007Exemplo" },
    })],
  ] as const) {
    it(`refuses ${what} as a bad gateway`, async () => {
      script = [{ status: 201, body: mutate(CERTIFICATE) }];
      await rejectsWith(issue(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
      assertNameNeverLogged();
    });
  }

  it("answers not_found for an unknown or another account's assessment", async () => {
    script = [{ status: 404, body: errorBody("NOT_FOUND") }];
    assert.deepEqual(await issue(), { status: "not_found" });
  });

  for (const reason of ["not_finished", "not_passed", "interview_not_finished", "report_missing"] as const) {
    it(`answers not_eligible with reason ${reason}`, async () => {
      script = [{ status: 409, body: errorBody("CERTIFICATE_NOT_ELIGIBLE", { reason }) }];
      assert.deepEqual(await issue(), { status: "not_eligible", reason });
    });
  }

  it("answers name_required when the account has no name", async () => {
    script = [{ status: 409, body: errorBody("CANDIDATE_NAME_REQUIRED") }];
    assert.deepEqual(await issue(), { status: "name_required" });
  });

  it("answers name_not_certifiable with the rule a legacy name breaks", async () => {
    script = [{ status: 409, body: errorBody("CANDIDATE_NAME_NOT_CERTIFIABLE", { rule: "normalization" }) }];
    assert.deepEqual(await issue(), { status: "name_not_certifiable", rule: "normalization" });
  });

  for (const [what, body] of [
    ["an unknown reason", errorBody("CERTIFICATE_NOT_ELIGIBLE", { reason: "scores_low" })],
    ["a missing reason", errorBody("CERTIFICATE_NOT_ELIGIBLE")],
    ["an unknown rule", errorBody("CANDIDATE_NAME_NOT_CERTIFIABLE", { rule: "made_up" })],
  ] as const) {
    it(`treats ${what} as a bad gateway, never as a refusal`, async () => {
      script = [{ status: 409, body }];
      await rejectsWith(issue(), "BAD_GATEWAY");
    });
  }

  it("keeps an unknown 409 code an error", async () => {
    script = [{ status: 409, body: errorBody("SOMETHING_ELSE") }];
    await rejectsWith(issue(), "CONFLICT", "SOMETHING_ELSE");
  });

  for (const [status, code, trpcCode] of [
    [503, "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE"],
    [500, "INTERNAL_ERROR", "INTERNAL_SERVER_ERROR"],
    [504, "UPSTREAM_TIMEOUT", "GATEWAY_TIMEOUT"],
    [403, "ORIGIN_NOT_ALLOWED", "FORBIDDEN"],
  ] as const) {
    it(`passes ${status} on as an error, never an outcome`, async () => {
      script = [{ status, body: errorBody(code) }];
      await rejectsWith(issue(), trpcCode, code);
    });
  }

  it("answers service unavailable when FastAPI cannot be reached", async () => {
    globalThis.fetch = async () => {
      throw new TypeError("fetch failed");
    };
    await rejectsWith(issue(), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });

  it("refuses an assessment id that is not a UUID before calling FastAPI", async () => {
    await rejectsWith(caller().api.certificate.issueCertificate({ assessmentId: "1 OR 1=1" }), "BAD_REQUEST");
    assert.equal(calls.length, 0);
  });

  it("refuses without a session cookie and never calls FastAPI", async () => {
    await rejectsWith(issue(null), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  it("renews the session and retries the issue once", async () => {
    script = [
      { status: 401, body: errorBody("UNAUTHENTICATED") },
      { status: 200, body: {}, setCookies: ["attest_access=access-2; Path=/"] },
      { status: 201, body: CERTIFICATE },
    ];
    assert.deepEqual(await issue(), { status: "issued", certificate: CERTIFICATE });
    assert.equal(calls.length, 3);
    assert.equal(calls[2]?.headers.get("cookie"), "attest_access=access-2; attest_refresh=refresh-1");
  });
});
