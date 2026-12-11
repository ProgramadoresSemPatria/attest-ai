import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it, mock } from "node:test";

import { verifyCertificate } from "@/server/services/certificateVerification";

import { at } from "./support/at";

const API = "http://api.internal:8000";
const ID = "0123456789abcdef".repeat(4);
const ROUTE = `${API}/api/v1/certificate/${ID}`;

// FastAPI's ADR 0004 reference answer (`apps/api/tests/test_certificate_verification_api.py`).
const SUMMARY = {
  candidateName: "Maria Silva",
  track: "data_engineer",
  issuedAt: "2026-12-12T14:03:07Z",
  technicalScore: 87,
  reasoningScore: 74,
  independenceScore: 91,
} as const;
const VALID = { status: "valid", certificate: SUMMARY };

type Answer = Response | Error | (() => Response);
let answers: Answer[];
let fetchMock: ReturnType<typeof mock.method<typeof globalThis, "fetch">>;
let logged: string[];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function raw(body: string, status = 200): Response {
  return new Response(body, { status, headers: { "content-type": "application/json" } });
}

function apiError(code: string, status: number, message = "Something."): Response {
  return json({ error: { code, message } }, status);
}

function answer(...next: Answer[]): void {
  answers.push(...next);
}

function requests(): Array<{ url: string; init: RequestInit }> {
  return fetchMock.mock.calls.map((call) => ({
    url: String(call.arguments[0]),
    init: call.arguments[1] ?? {},
  }));
}

beforeEach(() => {
  process.env.API_URL = API;
  answers = [];
  logged = [];
  fetchMock = mock.method(globalThis, "fetch", async () => {
    const next = answers.shift();
    if (next === undefined) throw new Error("unexpected fetch");
    if (next instanceof Error) throw next;
    return typeof next === "function" ? next() : next;
  });
  for (const level of ["error", "warn", "info", "log", "debug"] as const) {
    mock.method(console, level, (...args: unknown[]) => {
      logged.push(args.map(String).join(" "));
    });
  }
});

afterEach(() => {
  mock.restoreAll();
  delete process.env.API_URL;
});

describe("verifyCertificate: supported answers", () => {
  it("maps a valid answer to its six public fields, unchanged", async () => {
    answer(json(VALID));

    assert.deepEqual(await verifyCertificate(ID), { status: "valid", certificate: SUMMARY });
    assert.equal(fetchMock.mock.callCount(), 1);
    assert.equal(at(requests(), 0).url, ROUTE);
    assert.equal(at(requests(), 0).init.method, "GET");
  });

  it("accepts each track and the score bounds", async () => {
    for (const track of ["data_engineer", "ai_engineer", "full_stack_engineer"]) {
      for (const score of [0, 100]) {
        const certificate = { ...SUMMARY, track, technicalScore: score, reasoningScore: score, independenceScore: score };
        answer(json({ status: "valid", certificate }));
        assert.deepEqual(await verifyCertificate(ID), { status: "valid", certificate });
      }
    }
  });

  it("counts a name's length in code points, as the API does", async () => {
    const name = "😀".repeat(120); // 240 UTF-16 units, 120 code points
    answer(json({ status: "valid", certificate: { ...SUMMARY, candidateName: name } }));

    const result = await verifyCertificate(ID);
    assert.equal(result.status, "valid");
  });

  it("maps an invalid answer to invalid, with no certificate data", async () => {
    answer(json({ status: "invalid" }));

    assert.deepEqual(await verifyCertificate(ID), { status: "invalid" });
  });

  it("maps FastAPI's 404 NOT_FOUND to not_found", async () => {
    answer(apiError("NOT_FOUND", 404, "Not found."));

    assert.deepEqual(await verifyCertificate(ID), { status: "not_found" });
  });
});

describe("verifyCertificate: failures are unavailable, never a verdict", () => {
  const cases: Array<[string, () => Answer]> = [
    ["503 SERVICE_UNAVAILABLE", () => apiError("SERVICE_UNAVAILABLE", 503)],
    ["500 INTERNAL_ERROR", () => apiError("INTERNAL_ERROR", 500)],
    ["500 with no envelope", () => raw("Internal Server Error", 500)],
    ["404 that is not FastAPI's envelope", () => raw("<html>Not Found</html>", 404)],
    ["404 with another code", () => apiError("SERVICE_UNAVAILABLE", 404)],
    ["NOT_FOUND code on another status", () => apiError("NOT_FOUND", 410)],
    ["401 UNAUTHENTICATED", () => apiError("UNAUTHENTICATED", 401)],
    ["429", () => apiError("RATE_LIMITED", 429)],
    ["a redirect", () => new Response(null, { status: 302, headers: { location: "https://elsewhere.example/" } })],
    ["a network failure", () => new TypeError("fetch failed")],
    ["a timeout", () => new DOMException("The operation was aborted due to timeout", "TimeoutError")],
    ["an abort", () => new DOMException("aborted", "AbortError")],
  ];

  for (const [name, make] of cases) {
    it(`answers unavailable on ${name}`, async () => {
      answer(make());

      assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
      // One request only: no session refresh and no retry on an anonymous call.
      assert.equal(fetchMock.mock.callCount(), 1);
    });
  }

  it("answers unavailable without a request when API_URL is not set", async () => {
    delete process.env.API_URL;

    assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
    assert.equal(fetchMock.mock.callCount(), 0);
  });

  it("bounds the request with an abort signal", async () => {
    answer(json(VALID));

    await verifyCertificate(ID);
    assert.ok(at(requests(), 0).init.signal instanceof AbortSignal);
  });
});

describe("verifyCertificate: unexpected bodies never produce a verdict", () => {
  const bodies: Array<[string, () => Response]> = [
    ["malformed JSON", () => raw('{"status":"valid","certificate":')],
    ["an empty body", () => raw("")],
    ["HTML", () => new Response("<html></html>", { status: 200, headers: { "content-type": "text/html" } })],
    ["null", () => json(null)],
    ["an array", () => json([VALID])],
    ["an unknown status", () => json({ status: "revoked" })],
    ["no status", () => json({ certificate: SUMMARY })],
    ["valid without a certificate", () => json({ status: "valid" })],
    ["valid with a null certificate", () => json({ status: "valid", certificate: null })],
    ["invalid carrying a certificate", () => json({ status: "invalid", certificate: SUMMARY })],
    ["an extra top-level field", () => json({ ...VALID, salt: "00" })],
    ["a salt in the summary", () => json({ status: "valid", certificate: { ...SUMMARY, salt: "ab".repeat(16) } })],
    [
      "an assessment id in the summary",
      () => json({ status: "valid", certificate: { ...SUMMARY, assessmentId: "7d0c4b5e-9b7a-4c1e-8f00-000000000000" } }),
    ],
    ["an e-mail in the summary", () => json({ status: "valid", certificate: { ...SUMMARY, email: "a@b.example" } })],
    ["snake_case fields", () => json({ status: "valid", certificate: { ...SUMMARY, candidate_name: "x" } })],
  ];

  const summaries: Array<[string, Record<string, unknown>]> = [
    ["a missing field", Object.fromEntries(Object.entries(SUMMARY).filter(([key]) => key !== "reasoningScore"))],
    ["a negative score", { ...SUMMARY, technicalScore: -1 }],
    ["a score above 100", { ...SUMMARY, reasoningScore: 101 }],
    ["a fractional score", { ...SUMMARY, independenceScore: 87.5 }],
    ["a score as a string", { ...SUMMARY, technicalScore: "87" }],
    ["a null score", { ...SUMMARY, technicalScore: null }],
    ["a boolean score", { ...SUMMARY, technicalScore: true }],
    ["an unknown track", { ...SUMMARY, track: "devops_engineer" }],
    ["a track in another case", { ...SUMMARY, track: "Data_Engineer" }],
    ["an empty track", { ...SUMMARY, track: "" }],
    ["an empty name", { ...SUMMARY, candidateName: "" }],
    ["a name over 120 code points", { ...SUMMARY, candidateName: "a".repeat(121) }],
    ["a name with a control character", { ...SUMMARY, candidateName: "Maria\u0007Silva" }],
    ["a name with a C1 control character", { ...SUMMARY, candidateName: "Maria\u0085Silva" }],
    ["a name that is not a string", { ...SUMMARY, candidateName: 42 }],
    ["an issue time with an offset", { ...SUMMARY, issuedAt: "2026-12-12T14:03:07+00:00" }],
    ["an issue time without a zone", { ...SUMMARY, issuedAt: "2026-12-12T14:03:07" }],
    ["an issue time with fractions", { ...SUMMARY, issuedAt: "2026-12-12T14:03:07.123Z" }],
    ["an impossible date", { ...SUMMARY, issuedAt: "2026-02-30T14:03:07Z" }],
    ["an impossible hour", { ...SUMMARY, issuedAt: "2026-12-12T24:00:00Z" }],
    ["a year before 2000", { ...SUMMARY, issuedAt: "1999-12-31T23:59:59Z" }],
    ["an issue time as a number", { ...SUMMARY, issuedAt: 1797084187 }],
  ];

  for (const [name, make] of bodies) {
    it(`answers unavailable on ${name}`, async () => {
      answer(make());
      assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
    });
  }

  for (const [name, certificate] of summaries) {
    it(`answers unavailable on ${name}`, async () => {
      answer(json({ status: "valid", certificate }));
      assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
    });
  }

  it("answers unavailable on a name with a lone surrogate", async () => {
    answer(raw(JSON.stringify(VALID).replace("Maria Silva", "Maria \\ud800 Silva")));
    assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
  });
});

describe("verifyCertificate: identifiers", () => {
  const malformed: Array<[string, unknown]> = [
    ["empty", ""],
    ["upper case", ID.toUpperCase()],
    ["63 characters", ID.slice(1)],
    ["65 characters", `${ID}0`],
    ["not hex", `${ID.slice(1)}g`],
    ["surrounding spaces", ` ${ID} `],
    ["a trailing newline", `${ID}\n`],
    ["a path", `../../health`],
    ["a path after the id", `${ID}/../../health`],
    ["a query", `${ID}?x=1`],
    ["percent-encoded", encodeURIComponent(`${ID}/`)],
    ["not a string", 42],
    ["undefined", undefined],
  ];

  for (const [name, id] of malformed) {
    it(`answers not_found for ${name} without calling the API`, async () => {
      assert.deepEqual(await verifyCertificate(id as string), { status: "not_found" });
      assert.equal(fetchMock.mock.callCount(), 0);
    });
  }
});

describe("verifyCertificate: anonymous and never stored", () => {
  it("sends no cookie, authorization or visitor header: only accept", async () => {
    answer(json(VALID));

    await verifyCertificate(ID);
    const headers = new Headers(at(requests(), 0).init.headers);
    assert.deepEqual([...headers.keys()], ["accept"]);
    assert.equal(headers.get("accept"), "application/json");
    assert.equal(at(requests(), 0).init.body, undefined);
  });

  it("asks fetch not to store the answer and does not follow redirects", async () => {
    answer(json(VALID));

    await verifyCertificate(ID);
    assert.equal(at(requests(), 0).init.cache, "no-store");
    assert.equal(at(requests(), 0).init.redirect, "manual");
  });

  it("asks FastAPI again on every call: no memoized answer", async () => {
    answer(json(VALID), json({ status: "invalid" }), apiError("NOT_FOUND", 404), apiError("SERVICE_UNAVAILABLE", 503));

    assert.equal((await verifyCertificate(ID)).status, "valid");
    assert.equal((await verifyCertificate(ID)).status, "invalid");
    assert.equal((await verifyCertificate(ID)).status, "not_found");
    assert.equal((await verifyCertificate(ID)).status, "unavailable");
    assert.equal(fetchMock.mock.callCount(), 4);
  });

  it("does not fall back to an earlier answer when FastAPI fails", async () => {
    answer(json(VALID), new TypeError("fetch failed"));

    assert.equal((await verifyCertificate(ID)).status, "valid");
    assert.deepEqual(await verifyCertificate(ID), { status: "unavailable" });
  });
});

describe("verifyCertificate: logs", () => {
  it("never logs the identifier, a prefix of it, an upstream message or an unknown code", async () => {
    const secret = "upstream-detail-7f3a";
    answer(
      apiError("SERVICE_UNAVAILABLE", 503, secret),
      apiError("INTERNAL_ERROR", 500, secret),
      apiError(`EVIL\n${secret}`, 500, secret),
      raw(`{"status":"valid","certificate":{"candidateName":"${secret}"}}`),
      new TypeError(`fetch failed ${ROUTE}`),
      new DOMException(`timeout ${ROUTE}`, "TimeoutError"),
      json({ status: "valid", certificate: { ...SUMMARY, technicalScore: 101 } }),
      apiError("NOT_FOUND", 404, secret),
      json(VALID),
    );
    for (let i = 0; i < 9; i++) await verifyCertificate(ID);
    await verifyCertificate(`${ID.slice(0, 12)}-malformed`);

    assert.ok(logged.length > 0, "failures are logged");
    for (const line of logged) {
      assert.ok(!line.includes(ID.slice(0, 12)), `identifier in log: ${line}`);
      assert.ok(!line.includes(ID.slice(-12)), `identifier in log: ${line}`);
      assert.ok(!line.includes(secret), `upstream text in log: ${line}`);
      assert.ok(!line.includes(API), `API address in log: ${line}`);
      assert.ok(!line.includes("\n"), `multi-line log: ${line}`);
    }
  });
});
