import { CircleCheck, CircleMinus, LoaderCircle } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import type { AssessmentResults, Feedback, FeedbackPoint, ReportScores } from "@/schemas/assessmentResults";
import { formatStartDate, keyedByContent, type StepState } from "@/utils/assessmentResults";
import { SCORE_LABELS, SCORE_MAX } from "@/utils/certificateSummary";

export const RESULTS_TITLE_ID = "results-title";

type ResultsViewProps = {
  results: AssessmentResults;
  report: StepState<ReportScores>;
  feedback: StepState<Feedback>;
  onRetryReport: () => void;
  onRetryFeedback: () => void;
  onReload: () => void;
  /** The certificate block, rendered only when FastAPI stored the assessment as passed. */
  certificate: ReactNode;
};

/**
 * The candidate's own results (BR-007, BR-015): the report's three scores, the private feedback in four
 * parts and, for an assessment FastAPI stored as passed, the certificate block. Shows only what FastAPI
 * stored: no final score, weight, pass threshold or eligibility is computed here (BR-007, BR-008). Status is
 * never colour alone, and every score uses the same blue (BR-005).
 *
 * Printing: when a certificate sheet is on the page, everything here but the sheet is left off the paper
 * (`data-results-report`, `globals.css`).
 */
export function ResultsView({
  results,
  report,
  feedback,
  onRetryReport,
  onRetryFeedback,
  onReload,
  certificate,
}: ResultsViewProps) {
  const interviewOpen = OPEN_STATUSES.has(results.status) && !results.interviewFinished;
  return (
    <main aria-labelledby={RESULTS_TITLE_ID} className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-8 px-4 py-10">
      <div data-results-report className="flex flex-col gap-8">
        <header className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex flex-col gap-1">
            <h1 id={RESULTS_TITLE_ID} className="text-2xl font-semibold tracking-tight text-balance">
              {COPY.title} · <span translate="no">{TRACK_LABELS[results.track]}</span>
            </h1>
            <p className="text-sm text-muted-foreground">
              {COPY.startedOn} <time dateTime={results.createdAt}>{formatStartDate(results.createdAt)}</time> (UTC)
            </p>
          </div>
          <Verdict results={results} />
        </header>

        {interviewOpen ? (
          <Notice>
            {COPY.interviewOpen}{" "}
            <Link href={`${ROUTES.ASSESSMENT}/${results.assessmentId}`} className={LINK}>
              {COPY.backToAssessment}
            </Link>
          </Notice>
        ) : null}
        {results.status === "abandoned" ? <Notice>{COPY.abandoned}</Notice> : null}

        <Step
          state={report}
          working={COPY.reportWorking}
          pending={COPY.reportPending}
          onRetry={onRetryReport}
          onReload={onReload}
        >
          {(scores) => <Scores scores={scores} />}
        </Step>

        <Step
          state={feedback}
          working={COPY.feedbackWorking}
          pending={COPY.feedbackPending}
          onRetry={onRetryFeedback}
          onReload={onReload}
        >
          {(written) => <FeedbackParts feedback={written} />}
        </Step>
      </div>

      {results.status === "passed" ? certificate : null}
    </main>
  );
}

/** The challenge or the interview is still open: the results come after them. */
const OPEN_STATUSES: ReadonlySet<AssessmentResults["status"]> = new Set(["generating", "in_progress", "submitted", "interviewing"]);

const LINK =
  "font-medium text-link underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** FastAPI's stored verdict, with an icon; none decided yet (pending) says so in words. */
function Verdict({ results }: { results: AssessmentResults }) {
  if (results.status === "passed") {
    return (
      <p className="flex items-center gap-1.5 self-start rounded-md bg-success-muted px-2.5 py-1 text-sm font-medium text-success">
        <CircleCheck aria-hidden="true" className="size-4" />
        {COPY.verdict.passed}
      </p>
    );
  }
  if (results.status === "not_passed" || results.status === "abandoned") {
    return (
      <p className="flex items-center gap-1.5 self-start rounded-md bg-muted px-2.5 py-1 text-sm font-medium">
        <CircleMinus aria-hidden="true" className="size-4 text-muted-foreground" />
        {COPY.verdict.not_passed}
      </p>
    );
  }
  if (results.interviewFinished) {
    return <p className="max-w-60 text-sm text-pretty text-muted-foreground sm:text-right">{COPY.verdictOpen}</p>;
  }
  return null;
}

function Notice({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-border bg-card px-4 py-3 text-sm text-pretty">{children}</p>;
}

function Step<T>({
  state,
  working,
  pending,
  onRetry,
  onReload,
  children,
}: {
  state: StepState<T>;
  working: string;
  pending: string;
  onRetry: () => void;
  onReload: () => void;
  children: (value: T) => ReactNode;
}) {
  switch (state.kind) {
    case "ready":
      return children(state.value);
    case "none":
      return null;
    case "working":
      return (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <LoaderCircle aria-hidden="true" className="size-4 animate-spin motion-reduce:animate-none" />
          {working}
        </p>
      );
    case "pending":
      return <Retry message={pending} action={COPY.retry} onClick={onRetry} />;
    case "failed":
      return <Retry message={state.message} action={COPY.retry} onClick={onRetry} />;
    case "changed":
      return <Retry message={COPY.stepChanged} action={COPY.retry} onClick={onReload} />;
  }
}

function Retry({ message, action, onClick }: { message: string; action: string; onClick: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <p className="text-sm text-pretty">{message}</p>
      <Button type="button" variant="outline" onClick={onClick} className="h-11 sm:h-9">
        {action}
      </Button>
    </div>
  );
}

function Scores({ scores }: { scores: ReportScores }) {
  return (
    <section aria-labelledby="results-scores-title" className="flex flex-col gap-4">
      <h2 id="results-scores-title" className="text-lg font-semibold tracking-tight">
        {COPY.scores} <span className="text-sm font-normal text-muted-foreground">{COPY.scoresRange}</span>
      </h2>
      <dl className="grid gap-5 sm:grid-cols-3 sm:gap-8">
        {SCORE_LABELS.map(({ key, label }) => (
          <div key={key} className="flex flex-col gap-2">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="flex flex-col gap-2">
              <span className="font-mono text-3xl leading-none tabular-nums">
                {scores[key]}
                <span className="sr-only"> de {SCORE_MAX}</span>
              </span>
              <span aria-hidden="true" className="block h-1 overflow-hidden rounded-full bg-muted">
                <span
                  className="block h-full rounded-full bg-chart-1"
                  style={{ width: `${(scores[key] / SCORE_MAX) * 100}%` }}
                />
              </span>
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-sm text-muted-foreground">
        {COPY.finalScore}:{" "}
        <span className="font-mono text-base text-foreground tabular-nums">
          {scores.finalScore}
          <span className="sr-only"> de {SCORE_MAX}</span>
        </span>
      </p>
    </section>
  );
}

function FeedbackParts({ feedback }: { feedback: Feedback }) {
  const parts = [
    ["strengths", feedback.strengths],
    ["mistakes", feedback.mistakes],
    ["improvements", feedback.improvements],
  ] as const;
  return (
    <section aria-labelledby="results-feedback-title" className="flex flex-col gap-6">
      <h2 id="results-feedback-title" className="text-lg font-semibold tracking-tight">
        {COPY.feedback}
      </h2>
      {parts.map(([key, points]) => (
        <FeedbackPart key={key} title={COPY.feedbackParts[key]}>
          {points.length === 0 ? (
            <p className="text-sm text-muted-foreground">{COPY.feedbackEmpty}</p>
          ) : (
            <ul className="flex flex-col gap-4">
              {keyedByContent(points, (point) => `${point.text}\u0000${point.evidence}`).map(({ key: itemKey, item }) => (
                <FeedbackItem key={itemKey} point={item} />
              ))}
            </ul>
          )}
        </FeedbackPart>
      ))}
      <FeedbackPart title={COPY.feedbackParts.recommendations}>
        {feedback.recommendations.length === 0 ? (
          <p className="text-sm text-muted-foreground">{COPY.feedbackEmpty}</p>
        ) : (
          <ul className="flex list-disc flex-col gap-2 pl-5 text-base">
            {keyedByContent(feedback.recommendations, (topic) => topic).map(({ key, item }) => (
              <li key={key} className="text-pretty">
                {item}
              </li>
            ))}
          </ul>
        )}
      </FeedbackPart>
      <p className="border-t border-border pt-4 text-xs text-pretty text-muted-foreground">{COPY.feedbackFooter}</p>
    </section>
  );
}

function FeedbackPart({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-sm font-medium">{title}</h3>
      {children}
    </div>
  );
}

/** The AI's text, as text: React escapes it, and nothing renders it as markup or code (BR-015). */
function FeedbackItem({ point }: { point: FeedbackPoint }) {
  return (
    <li className="flex max-w-prose flex-col gap-1">
      <p className="text-base text-pretty whitespace-pre-line">{point.text}</p>
      {point.evidence ? (
        <p className="text-sm text-pretty whitespace-pre-line text-muted-foreground">
          {COPY.evidence}: {point.evidence}
        </p>
      ) : null}
    </li>
  );
}
