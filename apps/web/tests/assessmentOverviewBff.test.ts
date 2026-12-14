// The dashboard's BFF read (`assessment.getOverview`) run through the real tRPC router with `fetch` replaced by
// a scripted FastAPI. Every answer is a synthetic fixture shaped like `AccountAssessmentsOut` in
// `docs/assessment-api.md`; `assessmentJourneyApi.integration.test.ts` reads it from the real API.
import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";
import { isPreparing } from "@/utils/assessmentOverview";

import { at } from "./support/at";

const API = "http://fastapi.test";
const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const OLD = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";
const SESSION = "attest_access=access-1; attest_refresh=refresh-1";

function summary(overrides: Record<string, unknown> = {}) {
  return {
    id: ID,
    track: "data_engineer",
    status: "in_progress",
    started_at: "2026-12-12T10:00:00Z",
    deadline: "2026-12-12T11:00:00Z",
    ended_at: null,
    has_report: false,
    ...overrides,
  };
}

const ENDED = summary({ id: OLD, status: "passed", ended_at: "2026-11-01T11:00:00Z", deadline: null, has_report: true });

function answer(overrides: Record<string, unknown> = {}) {
  return {
    current: summary(),
    history: [ENDED],
    tracks: [
      { track: "data_engineer", availability: "in_progress", opens_at: null, assessment_id: ID },
      { track: "ai_engineer", availability: "unavailable", opens_at: null, assessment_id: null },
      { track: "full_stack_engineer", availability: "open", opens_at: null, assessment_id: null },
    ],
    wait_days: { same_track: 7, other_tracks: 3 },
    ...overrides,
  };
}

type Recorded = { url: string; method: string; headers: Headers };
let calls: Recorded[] = [];
let script: Array<{ status: number; body: unknown }> = [];
const originalFetch = globalThis.fetch;
const originalError = console.error;

beforeEach(() => {
  calls = [];
  script = [];
  process.env.API_URL = API;
  globalThis.fetch = async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET", headers: new Headers(init?.headers) });
    const next = script.shift();
    if (!next) throw new Error("FastAPI was called more often than scripted.");
    return new Response(JSON.stringify(next.body), { status: next.status, headers: { "content-type": "application/json" } });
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

describe("assessment.getOverview", () => {
  it("reads the account's own list and maps it field by field into the dashboard's view", async () => {
    script = [{ status: 200, body: answer() }];
    assert.deepEqual(await api().assessment.getOverview(), {
      current: {
        assessmentId: ID,
        track: "data_engineer",
        status: "in_progress",
        startedAt: "2026-12-12T10:00:00Z",
        deadline: "2026-12-12T11:00:00Z",
      },
      history: [
        {
          assessmentId: OLD,
          track: "data_engineer",
          status: "passed",
          startedAt: "2026-12-12T10:00:00Z",
          endedAt: "2026-11-01T11:00:00Z",
          hasReport: true,
        },
      ],
      tracks: [
        { track: "data_engineer", availability: "in_progress" },
        { track: "ai_engineer", availability: "unavailable" },
        { track: "full_stack_engineer", availability: "open" },
      ],
      waitDays: { sameTrack: 7, otherTracks: 3 },
    });
    const call = at(calls, 0);
    assert.equal(call.method, "GET");
    assert.equal(call.url, `${API}/api/v1/assessment`);
    assert.equal(call.headers.get("cookie"), SESSION);
  });

  it("passes a waiting track on with the date it opens, and no current assessment as none", async () => {
    const opens = "2027-01-11T11:00:00.123456+00:00";
    script = [
      {
        status: 200,
        body: answer({
          current: null,
          tracks: [{ track: "data_engineer", availability: "waiting", opens_at: opens, assessment_id: null }],
        }),
      },
    ];
    const overview = await api().assessment.getOverview();
    assert.equal(overview.current, null);
    assert.deepEqual(overview.tracks, [{ track: "data_engineer", availability: "waiting", opensAt: opens }]);
  });

  for (const status of ["submitted", "interviewing", "pending"]) {
    it(`keeps a current assessment ${status}`, async () => {
      script = [{ status: 200, body: answer({ current: summary({ status }) }) }];
      assert.equal((await api().assessment.getOverview()).current?.status, status);
    });
  }

  const outsideTheContract: Array<[string, Record<string, unknown>]> = [
    ["a current assessment being generated", { current: summary({ status: "generating" }) }],
    ["a current assessment that ended", { current: summary({ status: "passed", ended_at: "2026-12-12T11:00:00Z" }) }],
    ["a history entry still in progress", { history: [summary()] }],
    ["a history entry with no end", { history: [{ ...ENDED, ended_at: null }] }],
    ["a waiting track with no date", { tracks: [{ track: "data_engineer", availability: "waiting", opens_at: null, assessment_id: null }] }],
    ["an unknown availability", { tracks: [{ track: "data_engineer", availability: "soon", opens_at: null, assessment_id: null }] }],
    ["no waits", { wait_days: undefined }],
    ["a negative wait", { wait_days: { same_track: -1, other_tracks: 7 } }],
    ["a score on a summary", { history: [{ ...ENDED, final_score: 90 }] }],
    ["a certificate on a summary", { history: [{ ...ENDED, certificate_hash: "a".repeat(64) }] }],
  ];
  for (const [what, overrides] of outsideTheContract) {
    it(`refuses ${what} as a bad response, never dropped`, async () => {
      script = [{ status: 200, body: answer(overrides) }];
      await rejectsWith(api().assessment.getOverview(), "BAD_GATEWAY", "BAD_UPSTREAM_RESPONSE");
    });
  }

  it("keeps FastAPI's 503 an error", async () => {
    script = [{ status: 503, body: { error: { code: "SERVICE_UNAVAILABLE", message: "synthetic" } } }];
    await rejectsWith(api().assessment.getOverview(), "SERVICE_UNAVAILABLE", "SERVICE_UNAVAILABLE");
  });

  it("refuses without a session before asking FastAPI", async () => {
    await rejectsWith(api(null).assessment.getOverview(), "UNAUTHORIZED");
    assert.equal(calls.length, 0);
  });
});

describe("isPreparing", () => {
  it("is true only while no assessment is listed and a track is held by one in progress", () => {
    const tracks = [{ track: "data_engineer" as const, availability: "in_progress" as const }];
    const waitDays = { sameTrack: 7, otherTracks: 7 };
    assert.equal(isPreparing({ current: null, history: [], waitDays, tracks }), true);
    assert.equal(isPreparing({ current: null, history: [], waitDays, tracks: [{ track: "data_engineer", availability: "open" }] }), false);
    assert.equal(
      isPreparing({
        current: { assessmentId: ID, track: "data_engineer", status: "in_progress", startedAt: "2026-12-12T10:00:00Z", deadline: null },
        history: [],
        waitDays,
        tracks,
      }),
      false,
    );
    assert.equal(isPreparing(undefined), false);
  });
});
