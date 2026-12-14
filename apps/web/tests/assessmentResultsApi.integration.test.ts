// The results procedures against a real FastAPI over HTTP. Driven by
// `apps/api/tests/test_assessment_results_bff.py`, which starts the API with scripted AI providers, takes one
// assessment through the whole interview and passes its id and two logged-in sessions as JSON in
// `ATTEST_RESULTS_INTEGRATION`; skipped when that variable is unset, as in a plain `pnpm test`.
//
// The script the API runs: grading and feedback each fail on every attempt once (503), then answer; the
// grading answer takes two seconds, so a second request finds the step still running. Each step's state is
// computed with the page's own `reportState` and `feedbackState`, fed the error the way tRPC's client
// carries it (`data.httpStatus`).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";

import { TRPCError } from "@trpc/server";
import { getHTTPStatusCodeFromError } from "@trpc/server/http";

import type { AssessmentResults } from "@/schemas/assessmentResults";
import { appRouter } from "@/server/api/root";
import { feedbackState, needsFeedback, needsReport, reportState } from "@/utils/assessmentResults";

interface Fixture {
  assessmentId: string;
  origin: string;
  ownerCookie: string;
  otherCookie: string;
}

const raw = process.env.ATTEST_RESULTS_INTEGRATION;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

function caller(cookie: string) {
  if (!fixture) throw new Error("no fixture");
  const forwardHeaders = new Headers({ origin: fixture.origin, cookie });
  return appRouter.createCaller({ forwardHeaders, setCookies: [] as string[] });
}

/** The error as the browser's tRPC client would carry it: only its HTTP status matters to the page. */
function asClientError(error: unknown): { data: { httpStatus: number } } {
  assert.ok(error instanceof TRPCError, `expected a TRPCError, got ${String(error)}`);
  return { data: { httpStatus: getHTTPStatusCodeFromError(error) } };
}

async function rejection(work: Promise<unknown>): Promise<TRPCError> {
  try {
    await work;
  } catch (error) {
    assert.ok(error instanceof TRPCError);
    return error;
  }
  assert.fail("expected the call to fail");
}

const idle = { data: undefined, error: null, isFetching: false };

describe("results procedures against a running FastAPI", { skip: fixture ? false : "ATTEST_RESULTS_INTEGRATION is not set" }, () => {
  const sessionId = fixture?.assessmentId ?? "";
  const owner = () => caller(fixture?.ownerCookie ?? "");
  const other = () => caller(fixture?.otherCookie ?? "");
  let before: AssessmentResults;

  it("reads the finished interview as pending, with no report or feedback yet, and only the results fields", async () => {
    before = await owner().assessment.getResults({ sessionId });
    assert.deepEqual(Object.keys(before).sort(), [
      "assessmentId",
      "createdAt",
      "feedback",
      "interviewFinished",
      "notPassedReasons",
      "report",
      "status",
      "track",
    ]);
    assert.equal(before.assessmentId, sessionId);
    assert.equal(before.status, "pending");
    assert.equal(before.interviewFinished, true);
    assert.equal(before.report, null);
    assert.equal(before.feedback, null);
    assert.deepEqual(before.notPassedReasons, []);
    assert.equal(needsReport(before), true);
  });

  it("leaves the report pending while no provider answers (503, BR-018)", async () => {
    const error = await rejection(owner().assessment.requestReport({ sessionId }));
    assert.equal(error.code, "SERVICE_UNAVAILABLE");
    assert.deepEqual(reportState(before, { ...idle, error: asClientError(error) }), { kind: "pending" });
    const after = await owner().assessment.getResults({ sessionId });
    assert.equal(after.report, null);
    assert.equal(after.status, "pending");
  });

  it("grades once on retry; a concurrent request sees the step running and stays pending", async () => {
    const first = owner().assessment.requestReport({ sessionId });
    await sleep(500);
    const second = await owner().assessment.requestReport({ sessionId });
    assert.deepEqual(second, { status: "conflict", reason: "step_running" });
    assert.deepEqual(reportState(before, { ...idle, data: second }), { kind: "pending" });

    const outcome = await first;
    assert.equal(outcome.status, "ready");
    assert.deepEqual(reportState(before, { ...idle, data: outcome }).kind, "ready");

    // Asked again: the stored scores, with no new AI call (the script has no grading reply left).
    const again = await owner().assessment.requestReport({ sessionId });
    assert.deepEqual(again, outcome);
  });

  it("ends the assessment with the stored grade (BR-007), and asks for the feedback after the end", async () => {
    const results = await owner().assessment.getResults({ sessionId });
    assert.equal(results.status, "passed");
    assert.equal(results.report?.passed, true);
    assert.notEqual(results.report, null);
    assert.equal(reportState(results, idle).kind, "ready");
    assert.equal(needsFeedback(results, results.report), true);
  });

  it("leaves the feedback pending while no provider answers, then stores it on retry", async () => {
    const pending = await owner().assessment.getResults({ sessionId });
    const error = await rejection(owner().assessment.requestFeedback({ sessionId }));
    assert.equal(error.code, "SERVICE_UNAVAILABLE");
    assert.deepEqual(feedbackState(pending, pending.report, { ...idle, error: asClientError(error) }), { kind: "pending" });

    const outcome = await owner().assessment.requestFeedback({ sessionId });
    assert.equal(outcome.status, "ready");
    const results = await owner().assessment.getResults({ sessionId });
    assert.equal(results.status, "passed");
    assert.notEqual(results.feedback, null);
    assert.equal(feedbackState(results, results.report, idle).kind, "ready");
    assert.equal(reportState(results, idle).kind, "ready");
  });

  it("issues the passed assessment's certificate once, and answers not found to another account", async () => {
    const issued = await owner().certificate.issueCertificate({ assessmentId: sessionId });
    assert.equal(issued.status, "issued");
    const again = await owner().certificate.issueCertificate({ assessmentId: sessionId });
    assert.equal(again.status, "existing");

    const read = await rejection(other().assessment.getResults({ sessionId }));
    assert.equal(read.code, "NOT_FOUND");
    const report = await rejection(other().assessment.requestReport({ sessionId }));
    assert.equal(report.code, "NOT_FOUND");
    const feedback = await rejection(other().assessment.requestFeedback({ sessionId }));
    assert.equal(feedback.code, "NOT_FOUND");
    assert.deepEqual(await other().certificate.issueCertificate({ assessmentId: sessionId }), { status: "not_found" });
  });
});
