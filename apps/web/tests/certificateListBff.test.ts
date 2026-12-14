// The BFF side of the candidate's certificate list, run through the real tRPC router with `fetch` replaced by
// a scripted FastAPI. Every answer is a synthetic fixture shaped like the agreed contract of
// `GET /api/v1/account/certificates`; no FastAPI, database or browser is involved.
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import type { CertificateListInput } from "@/schemas/certificateList";
import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

const API = "http://fastapi.test";
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";
const HASH_A = "ab".repeat(32);
const HASH_B = "0f".repeat(32);
const ASSESSMENT_A = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const ASSESSMENT_B = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";

const VALID = {
  integrity: "valid",
  certificateHash: HASH_A,
  assessmentId: ASSESSMENT_A,
  track: "data_engineer",
  issuedAt: "2026-12-11T10:00:00Z",
};
const INVALID = { integrity: "invalid", certificateHash: HASH_B, assessmentId: ASSESSMENT_B };

type Recorded = { url: string; method: string; headers: Headers };
type Scripted = { status: number; body?: unknown };

let calls: Recorded[] = [];
let script: Scripted[] = [];
let logged: string[] = [];
const originalFetch = globalThis.fetch;
const originalError = console.error;
const originalWarn = console.warn;
const originalLog = console.log;

function errorBody(code: string) {
  return { error: { code, message: "synthetic message" } };
}

beforeEach(() => {
  calls = [];
  script = [];
  logged = [];
  process.env.API_URL = API;
  globalThis.fetch = async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", headers: new Headers(init?.headers) });
    const next = script.shift();
    if (!next) throw new Error("FastAPI was called more often than scripted.");
    return new Response(next.body === undefined ? null : JSON.stringify(next.body), {
      status: next.status,
      headers: { "content-type": "application/json" },
    });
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

function list(input: CertificateListInput = {}, cookie: string | null = SESSION) {
  const forwardHeaders = new Headers({ origin: "https://attest.example" });
  if (cookie) forwardHeaders.set("cookie", cookie);
  return appRouter.createCaller({ forwardHeaders, setCookies: [] }).certificate.listMine(input);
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

function assertNoIdentifierLogged() {
  for (const line of logged) {
    for (const hash of [HASH_A, HASH_B]) assert.ok(!line.includes(hash), "a whole certificate id reached the log");
    assert.ok(!line.includes("access-1") && !line.includes("refresh-1"), "a token reached the log");
  }
}

describe("certificate.listMine", () => {
  it("forwards the session and returns FastAPI's page as parsed, valid and invalid kept apart", async () => {
    script = [{ status: 200, body: { items: [VALID, INVALID], nextCursor: "c2" } }];
    assert.deepEqual(await list(), { items: [VALID, INVALID], nextCursor: "c2" });
    assert.equal(calls.length, 1);
    assert.equal(calls[0]?.url, `${API}/api/v1/account/certificates`);
    assert.equal(calls[0]?.method, "GET");
    assert.equal(calls[0]?.headers.get("cookie"), SESSION);
    assertNoIdentifierLogged();
  });

  it("returns an empty page as empty, with no next page", async () => {
    script = [{ status: 200, body: { items: [], nextCursor: null } }];
    assert.deepEqual(await list(), { items: [], nextCursor: null });
  });

  it("sends the limit and passes the cursor back exactly as FastAPI gave it, encoded", async () => {
    const cursor = "eyJpIjoiMjAyNi0xMi0xMVQxMDowMDowMFoiLCJoIjoiYWIifQ==+/&x";
    script = [{ status: 200, body: { items: [VALID], nextCursor: null } }];
    await list({ limit: 1, cursor });
    const url = new URL(calls[0]?.url ?? "");
    assert.equal(url.pathname, "/api/v1/account/certificates");
    assert.equal(url.searchParams.get("limit"), "1");
    assert.equal(url.searchParams.get("cursor"), cursor);
    assert.equal([...url.searchParams.keys()].length, 2);
  });

  it("asks for the first page when the cursor is null, as an infinite query starts", async () => {
    script = [{ status: 200, body: { items: [], nextCursor: null } }];
    await list({ cursor: null });
    assert.equal(calls[0]?.url, `${API}/api/v1/account/certificates`);
  });

  for (const input of [{ limit: 0 }, { limit: 51 }, { limit: 1.5 }, { cursor: "" }, { cursor: "x".repeat(257) }]) {
    it(`refuses ${JSON.stringify(input).slice(0, 40)} before asking FastAPI`, async () => {
      await rejectsWith(list(input), "BAD_REQUEST");
      assert.equal(calls.length, 0);
    });
  }

  it("refuses a request without a session before asking FastAPI", async () => {
    await rejectsWith(list({}, null), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });

  const outsideTheContract: Array<[string, unknown]> = [
    ["a salt on a valid item", { items: [{ ...VALID, salt: "00".repeat(32) }], nextCursor: null }],
    ["a record format on a valid item", { items: [{ ...VALID, format: "attest.certificate.v1" }], nextCursor: null }],
    ["a name and scores on a valid item", { items: [{ ...VALID, candidateName: "Ana", technicalScore: 80 }], nextCursor: null }],
    ["a track on an invalid item", { items: [{ ...INVALID, track: "data_engineer" }], nextCursor: null }],
    ["an issue time on an invalid item", { items: [{ ...INVALID, issuedAt: "2026-12-11T10:00:00Z" }], nextCursor: null }],
    ["an unknown integrity", { items: [{ ...INVALID, integrity: "unknown" }], nextCursor: null }],
    ["a valid item without its track", { items: [{ ...VALID, track: undefined }], nextCursor: null }],
    ["an unknown track", { items: [{ ...VALID, track: "devops_engineer" }], nextCursor: null }],
    ["an uppercase hash", { items: [{ ...VALID, certificateHash: HASH_A.toUpperCase() }], nextCursor: null }],
    ["a short hash", { items: [{ ...VALID, certificateHash: "ab" }], nextCursor: null }],
    ["an assessment id that is not a UUID", { items: [{ ...VALID, assessmentId: "1" }], nextCursor: null }],
    ["an issue time with an offset", { items: [{ ...VALID, issuedAt: "2026-12-11T07:00:00-03:00" }], nextCursor: null }],
    ["more items than a page holds", { items: Array.from({ length: 51 }, () => VALID), nextCursor: null }],
    ["an empty cursor", { items: [], nextCursor: "" }],
    ["no nextCursor", { items: [] }],
    ["an extra top-level field", { items: [], nextCursor: null, total: 3 }],
    ["a bare list", [VALID]],
  ];
  for (const [what, body] of outsideTheContract) {
    it(`refuses an answer with ${what} as a bad response, never a list`, async () => {
      script = [{ status: 200, body }];
      await rejectsWith(list(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
      assertNoIdentifierLogged();
    });
  }

  for (const [status, code, trpcCode] of [
    [422, "VALIDATION_ERROR", "UNPROCESSABLE_CONTENT"],
    [500, "INTERNAL_ERROR", "INTERNAL_SERVER_ERROR"],
    [503, "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE"],
    [504, "UPSTREAM_TIMEOUT", "GATEWAY_TIMEOUT"],
  ] as const) {
    it(`keeps ${status} an error, never an empty list`, async () => {
      script = [{ status, body: errorBody(code) }];
      await rejectsWith(list(), trpcCode, code);
    });
  }

  it("answers service unavailable when FastAPI cannot be reached", async () => {
    globalThis.fetch = async () => {
      throw new TypeError("fetch failed");
    };
    await rejectsWith(list(), "SERVICE_UNAVAILABLE");
  });

  it("renews an expired access token once and asks again", async () => {
    script = [
      { status: 401, body: errorBody("UNAUTHENTICATED") },
      { status: 204 },
      { status: 200, body: { items: [VALID], nextCursor: null } },
    ];
    assert.deepEqual(await list(), { items: [VALID], nextCursor: null });
    assert.deepEqual(
      calls.map((call) => new URL(call.url).pathname),
      ["/api/v1/account/certificates", "/api/v1/auth/refresh", "/api/v1/account/certificates"],
    );
  });
});

describe("issued document reads", () => {
  const getMine = (cookie = SESSION) => appRouter.createCaller({
    forwardHeaders: new Headers({ cookie }), setCookies: [],
  }).certificate.getMine({ assessmentId: ASSESSMENT_A });

  it("reads later owner pages and verifies anonymously, without issuance", async () => {
    const certificate = {
      candidateName: "João Silva", track: VALID.track, issuedAt: VALID.issuedAt,
    };
    script.push(
      { status: 200, body: { items: [INVALID], nextCursor: HASH_B } },
      { status: 200, body: { items: [VALID], nextCursor: null } },
      { status: 200, body: { status: "valid", certificate } },
    );
    assert.deepEqual(await getMine(), { certificateHash: HASH_A, certificate });
    assert.equal(calls.length, 3);
    assert.ok(calls.every(call => call.method === "GET"));
    assert.equal(calls[2]?.headers.has("cookie"), false);
    assert.equal(calls[2]?.url, API + "/api/v1/certificate/" + HASH_A);
  });

  it("refuses a verification response that carries private scores before download", async () => {
    const certificate = {
      candidateName: "João Silva", track: VALID.track, issuedAt: VALID.issuedAt,
      technicalScore: 90, reasoningScore: 82, independenceScore: 75,
    };
    script.push(
      { status: 200, body: { items: [VALID], nextCursor: null } },
      { status: 200, body: { status: "valid", certificate } },
    );
    await rejectsWith(getMine(), "SERVICE_UNAVAILABLE");
  });

  it("denies missing sessions, other accounts, invalid records and failed verification", async () => {
    await rejectsWith(getMine(""), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
    for (const items of [[], [INVALID], [{ ...INVALID, assessmentId: ASSESSMENT_A }]]) {
      script.push({ status: 200, body: { items, nextCursor: null } });
      await rejectsWith(getMine(), "NOT_FOUND");
    }
    assert.equal(calls.length, 3);
    script.push({ status: 200, body: { items: [VALID], nextCursor: null } },
      { status: 200, body: { status: "invalid" } });
    await rejectsWith(getMine(), "NOT_FOUND");
  });
});
