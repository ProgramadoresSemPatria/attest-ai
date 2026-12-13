// The results page's state derivation and rendering, from synthetic fixtures. No FastAPI, query client or
// browser: the hook's inputs are given directly and the view is rendered to static markup.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { CertificateDocument } from "@/components/certificate/certificateDocument";
import { CertificateDocumentView } from "@/components/certificate/certificateDocumentView";
import { ResultsView } from "@/components/results/resultsView";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import type {
  AssessmentResults,
  Feedback,
  FeedbackOutcome,
  ReportOutcome,
  ReportScores,
} from "@/schemas/assessmentResults";
import type { TrackAvailability } from "@/schemas/dashboard";
import type { CertificateSummary } from "@/schemas/certificateVerification";
import {
  feedbackState,
  formatStartDate,
  keyedByContent,
  needsFeedback,
  needsReport,
  reportState,
  type StepRequest,
  type StepState,
} from "@/utils/assessmentResults";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const REPORT: ReportScores = { technicalScore: 81, reasoningScore: 74, independenceScore: 90, finalScore: 81, passed: true };
const FEEDBACK: Feedback = {
  strengths: [{ text: "Usou ROW_NUMBER corretamente.", evidence: "linha 4" }],
  mistakes: [{ text: "<script>alert(1)</script>", evidence: "" }],
  improvements: [],
  recommendations: ["Funções de janela", "Funções de janela"],
};

function results(overrides: Partial<AssessmentResults> = {}): AssessmentResults {
  return {
    assessmentId: ID,
    track: "data_engineer",
    status: "pending",
    createdAt: "2026-12-11T23:30:00.5Z",
    notPassedReasons: [],
    interviewFinished: true,
    report: null,
    feedback: null,
    ...overrides,
  };
}

const IDLE: StepRequest<never> = { data: undefined, error: null, isFetching: false };
const FETCHING: StepRequest<never> = { data: undefined, error: null, isFetching: true };
const failedWith = (httpStatus: number, apiCode: string | null = null): StepRequest<never> => ({
  data: undefined,
  error: { data: { httpStatus, apiCode, code: "X" } },
  isFetching: false,
});

describe("which step FastAPI is asked for", () => {
  it("asks for the report only while the grade is pending (BR-018)", () => {
    assert.equal(needsReport(results()), true);
    assert.equal(needsReport(results({ report: REPORT })), false);
    for (const status of ["in_progress", "submitted", "interviewing", "passed", "not_passed", "abandoned"] as const) {
      assert.equal(needsReport(results({ status })), false, status);
    }
  });

  it("asks for the feedback only after a report, with no feedback, also after the assessment ended", () => {
    assert.equal(needsFeedback(results(), null), false);
    assert.equal(needsFeedback(results(), REPORT), true);
    assert.equal(needsFeedback(results({ status: "passed", report: REPORT }), REPORT), true);
    assert.equal(needsFeedback(results({ status: "not_passed", report: REPORT }), REPORT), true);
    assert.equal(needsFeedback(results({ feedback: FEEDBACK }), REPORT), false);
    assert.equal(needsFeedback(results({ status: "abandoned" }), REPORT), false);
  });
});

describe("report and feedback states", () => {
  it("shows what FastAPI stored, whatever the request is doing", () => {
    assert.deepEqual(reportState(results({ report: REPORT }), failedWith(503)), { kind: "ready", value: REPORT });
    assert.deepEqual(feedbackState(results({ feedback: FEEDBACK }), REPORT, FETCHING), {
      kind: "ready",
      value: FEEDBACK,
    });
  });

  it("shows nothing and asks nothing while the interview is open or the assessment is abandoned", () => {
    assert.deepEqual(reportState(results({ status: "interviewing", interviewFinished: false }), IDLE), { kind: "none" });
    assert.deepEqual(reportState(results({ status: "abandoned" }), IDLE), { kind: "none" });
    assert.deepEqual(feedbackState(results(), null, IDLE), { kind: "none" });
  });

  it("is working while the request runs, and ready with FastAPI's answer", () => {
    assert.deepEqual(reportState(results(), FETCHING), { kind: "working" });
    const ready: StepRequest<ReportOutcome> = { data: { status: "ready", report: REPORT }, error: null, isFetching: false };
    assert.deepEqual(reportState(results(), ready), { kind: "ready", value: REPORT });
    const written: StepRequest<FeedbackOutcome> = {
      data: { status: "ready", feedback: FEEDBACK },
      error: null,
      isFetching: false,
    };
    assert.deepEqual(feedbackState(results(), REPORT, written), { kind: "ready", value: FEEDBACK });
  });

  it("is pending, never failed or passed, when no AI provider answered or the call timed out (BR-018)", () => {
    assert.deepEqual(reportState(results(), failedWith(503, "SERVICE_UNAVAILABLE")), { kind: "pending" });
    assert.deepEqual(reportState(results(), failedWith(504)), { kind: "pending" });
    assert.deepEqual(feedbackState(results(), REPORT, failedWith(503)), { kind: "pending" });
  });

  it("is failed with a message for any other error", () => {
    const state = reportState(results(), failedWith(502, "BAD_UPSTREAM_RESPONSE"));
    assert.equal(state.kind, "failed");
  });

  it("asks for a reload when FastAPI says the assessment moved on", () => {
    const conflict: StepRequest<ReportOutcome> = {
      data: { status: "conflict", reason: "report_missing" },
      error: null,
      isFetching: false,
    };
    assert.deepEqual(reportState(results(), conflict), { kind: "changed" });
  });

  it("is pending when another request still holds the step, so asking again reads its result", () => {
    const running: StepRequest<FeedbackOutcome> = {
      data: { status: "conflict", reason: "step_running" },
      error: null,
      isFetching: false,
    };
    assert.deepEqual(feedbackState(results(), REPORT, running), { kind: "pending" });
  });
});

describe("keyedByContent", () => {
  it("gives repeats distinct, stable keys", () => {
    assert.deepEqual(
      keyedByContent(["a", "b", "a", "a"], (item) => item).map(({ key }) => key),
      ["a", "b", "a#1", "a#2"],
    );
  });
});

describe("formatStartDate", () => {
  it("shows the start date in UTC", () => {
    assert.equal(formatStartDate("2026-12-11T23:30:00.5Z"), "11/12/2026");
    assert.equal(formatStartDate("2026-12-11T23:30:00-03:00"), "12/12/2026");
  });
});

const CERTIFICATE_SENTINEL = <p>SENTINEL-CERTIFICATE-BLOCK</p>;

function render(
  data: AssessmentResults,
  report: StepState<ReportScores> = data.report ? { kind: "ready", value: data.report } : { kind: "none" },
  feedback: StepState<Feedback> = data.feedback ? { kind: "ready", value: data.feedback } : { kind: "none" },
  tracks: TrackAvailability[] = [],
): string {
  const noop = () => undefined;
  return renderToStaticMarkup(
    <ResultsView
      results={data}
      report={report}
      feedback={feedback}
      tracks={tracks}
      onRetryReport={noop}
      onRetryFeedback={noop}
      onReload={noop}
      certificate={CERTIFICATE_SENTINEL}
    />,
  );
}

function text(markup: string): string {
  return markup
    .replace(/<[^>]+>/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
}

describe("ResultsView", () => {
  it("shows the track, the UTC start date, the three scores and the four feedback parts", () => {
    const visible = text(render(results({ report: REPORT, feedback: FEEDBACK })));
    for (const part of [
      "Relatório · Data Engineer",
      "Iniciada em 11/12/2026 (UTC)",
      "Competência técnica 81",
      "Raciocínio 74",
      "Independence Score 90",
      COPY.feedbackParts.strengths,
      "Usou ROW_NUMBER corretamente. Com base em: linha 4",
      COPY.feedbackParts.mistakes,
      COPY.feedbackParts.improvements,
      COPY.feedbackEmpty,
      COPY.feedbackParts.recommendations,
      "Funções de janela Funções de janela",
      COPY.feedbackFooter,
    ]) {
      assert.ok(visible.includes(part), part);
    }
  });

  it("names each score as a progress bar out of 100, and shows FastAPI's stored final score once", () => {
    const markup = render(results({ report: REPORT, feedback: FEEDBACK }));
    assert.equal(markup.match(/role="progressbar"/g)?.length, 3);
    for (const value of ["81 de 100", "74 de 100", "90 de 100"]) {
      assert.ok(markup.includes(`aria-valuetext="${value}"`), value);
    }
    assert.equal(markup.match(/Nota final/g)?.length, 1);
    assert.ok(text(markup).includes(`${COPY.finalScore} ${REPORT.finalScore} de 100`));
  });

  it("renders the AI's feedback as escaped text, never markup", () => {
    const markup = render(results({ report: REPORT, feedback: FEEDBACK }));
    assert.ok(!markup.includes("<script>"));
    assert.ok(markup.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  });

  it("draws 0 and 100 at the bars' ends, one blue for every score", () => {
    const markup = render(
      results({ report: { technicalScore: 0, reasoningScore: 100, independenceScore: 50, finalScore: 48, passed: false } }),
    );
    assert.deepEqual(
      [...markup.matchAll(/style="[^"]*width:([^;"]+)"[^>]*data-slot="progress-indicator"/g)].map(([, width]) => width),
      ["0%", "100%", "50%"],
    );
    assert.equal(markup.match(/bg-chart-1/g)?.length, 3);
  });

  it("shows the certificate block only for an assessment FastAPI stored as passed", () => {
    for (const status of ["pending", "not_passed", "abandoned"] as const) {
      assert.ok(!render(results({ status, report: REPORT })).includes("SENTINEL-CERTIFICATE-BLOCK"), status);
    }
    assert.ok(render(results({ status: "passed", report: REPORT })).includes("SENTINEL-CERTIFICATE-BLOCK"));
  });

  it("states FastAPI's verdict with an icon and words, and says when none is decided yet (BR-018)", () => {
    assert.match(render(results({ status: "passed", report: REPORT })), /<svg[^>]*aria-hidden="true"[^>]*>.*?<\/svg>Aprovado/);
    assert.ok(text(render(results({ status: "not_passed", report: REPORT }))).includes("Não aprovado"));
    const open = text(render(results({ report: REPORT })));
    assert.ok(open.includes(COPY.verdictOpen));
    assert.ok(!open.includes("Aprovado") && !open.includes("Não aprovado"));
  });

  it("sends an assessment whose interview is open back to it, with no report", () => {
    const markup = render(results({ status: "interviewing", interviewFinished: false }));
    assert.ok(text(markup).includes(COPY.interviewOpen));
    assert.match(markup, new RegExp(`href="/assessment/${ID}"`));
    assert.ok(!markup.includes("results-scores-title"));
  });

  it("says an abandoned assessment counts as not passed and gives no certificate", () => {
    assert.ok(text(render(results({ status: "abandoned", interviewFinished: false }))).includes(COPY.abandoned));
  });

  it("says why nothing was graded: no solution sent, or the time ended first (BR-015)", () => {
    for (const reason of ["nothing_answered", "time_over"] as const) {
      const visible = text(render(results({ status: "not_passed", notPassedReasons: [reason] })));
      assert.ok(visible.includes(`${COPY.notPassedTitle} ${COPY.notPassedReasons[reason]}`), reason);
      assert.ok(!visible.includes(COPY.finalScore), reason);
    }
  });

  it("names every pass rule a grade missed, beside the scores and the feedback (BR-007)", () => {
    const visible = text(
      render(
        results({ status: "not_passed", notPassedReasons: ["few_solved_parts", "low_reasoning"], report: REPORT, feedback: FEEDBACK }),
      ),
    );
    for (const part of [
      COPY.notPassedReasons.few_solved_parts,
      COPY.notPassedReasons.low_reasoning,
      COPY.finalScore,
      COPY.feedbackParts.mistakes,
    ]) {
      assert.ok(visible.includes(part), part);
    }
    assert.ok(!visible.includes(COPY.notPassedReasons.low_final_score));
  });

  it("says when each waiting track opens after not passing or abandoning, and never after a pass (BR-014)", () => {
    const tracks: TrackAvailability[] = [
      { track: "data_engineer", availability: "waiting", opensAt: "2027-01-10T12:00:00Z" },
      { track: "ai_engineer", availability: "unavailable" },
      { track: "full_stack_engineer", availability: "waiting", opensAt: "2026-12-18T12:00:00Z" },
    ];
    const shown = (status: AssessmentResults["status"]) =>
      text(render(results({ status, notPassedReasons: [] }), undefined, undefined, tracks));
    for (const status of ["not_passed", "abandoned"] as const) {
      assert.ok(shown(status).includes("Data Engineer reabre em 10/01/2027 Full Stack Engineer reabre em 18/12/2026"), status);
      assert.ok(!shown(status).includes("AI Engineer"), status);
    }
    assert.ok(!shown("passed").includes("reabre em"));
  });

  it("announces the report and feedback being produced", () => {
    const markup = render(results(), { kind: "working" }, { kind: "none" });
    assert.match(markup, new RegExp(`role="status"[^>]*>.*?${COPY.reportWorking}`));
  });

  it("keeps the scores when only the feedback is pending, and offers to try again", () => {
    const visible = text(render(results({ report: REPORT }), { kind: "ready", value: REPORT }, { kind: "pending" }));
    assert.ok(visible.includes("Competência técnica 81"));
    assert.ok(visible.includes(`${COPY.feedbackPending} ${COPY.retry}`));
  });

  it("says a pending report issued no certificate, and offers to try again", () => {
    const markup = render(results(), { kind: "pending" }, { kind: "none" });
    assert.match(markup, /role="alert"/);
    assert.ok(text(markup).includes(`${COPY.reportPending} ${COPY.retry}`));
  });

  it("shows a failure's message, and asks for a reload when the assessment moved on", () => {
    assert.ok(text(render(results(), { kind: "failed", message: "Falha sintética." }, { kind: "none" })).includes("Falha sintética."));
    assert.ok(text(render(results(), { kind: "changed" }, { kind: "none" })).includes(COPY.stepChanged));
  });

  it("marks the report part so a printed certificate sheet prints alone", () => {
    assert.match(render(results({ report: REPORT })), /<div data-results-report="true" class=/);
  });
});

describe("CertificateDocumentView", () => {
  const CERTIFICATE: CertificateSummary = {
    candidateName: "Ana Exemplo",
    track: "data_engineer",
    issuedAt: "2026-12-11T10:00:00Z",
  };
  const HASH = "ab".repeat(32);

  it("draws exactly what the server component draws, given the same configured origin", () => {
    const saved = process.env.PUBLIC_ORIGIN;
    process.env.PUBLIC_ORIGIN = "https://attest.example";
    try {
      assert.equal(
        renderToStaticMarkup(<CertificateDocumentView certificateId={HASH} certificate={CERTIFICATE} origin="https://attest.example" />),
        renderToStaticMarkup(<CertificateDocument certificateId={HASH} certificate={CERTIFICATE} />),
      );
    } finally {
      if (saved === undefined) delete process.env.PUBLIC_ORIGIN;
      else process.env.PUBLIC_ORIGIN = saved;
    }
  });

  it("refuses an origin that is not a bare https origin", () => {
    for (const origin of ["http://attest.example", "https://attest.example/verify", ""]) {
      assert.throws(
        () => renderToStaticMarkup(<CertificateDocumentView certificateId={HASH} certificate={CERTIFICATE} origin={origin} />),
        /public origin/,
      );
    }
  });
});
