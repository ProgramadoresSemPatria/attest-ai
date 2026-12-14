import { CircleCheck, CircleMinus, LoaderCircle } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { ReportFeedback } from "@/components/results/reportFeedback";
import { ReportScores } from "@/components/results/reportScores";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import type { TrackAvailability } from "@/schemas/dashboard";
import type { AssessmentResults, Feedback, NotPassedReason, ReportScores as Scores } from "@/schemas/assessmentResults";
import { formatStartDate, type StepState } from "@/utils/assessmentResults";
import { formatOpensOn } from "@/utils/dashboard";

export const RESULTS_TITLE_ID = "results-title";

type ResultsViewProps = {
  results: AssessmentResults;
  report: StepState<Scores>;
  feedback: StepState<Feedback>;
  /** Each track's availability as FastAPI says it; empty until read, or when it could not be. */
  tracks: TrackAvailability[];
  onRetryReport: () => void;
  onRetryFeedback: () => void;
  onReload: () => void;
  /** The certificate block, rendered only when FastAPI stored the assessment as passed. */
  certificate: ReactNode;
};

/**
 * The candidate's own results (BR-007, BR-015, BR-018): the final score and the three scores, the private
 * feedback in four parts and, for an assessment FastAPI stored as passed, the certificate block, which offers
 * to issue it when none is issued yet. A pending grade says so and asks again. Shows only what FastAPI stored:
 * no score, weight, pass or eligibility is computed here (BR-007, BR-008). Status is never colour alone, and
 * every score uses the same blue (BR-005).
 *
 * Printing: when a certificate sheet is on the page, everything here but the sheet is left off the paper
 * (`data-results-report`, `globals.css`).
 */
export function ResultsView({
  results,
  report,
  feedback,
  tracks,
  onRetryReport,
  onRetryFeedback,
  onReload,
  certificate,
}: ResultsViewProps) {
  const endedWithoutPass = results.status === "not_passed" || results.status === "abandoned";
  const interviewOpen = OPEN_STATUSES.has(results.status) && !results.interviewFinished;
  return (
    <main aria-labelledby={RESULTS_TITLE_ID} className="mx-auto flex w-full max-w-180 flex-1 flex-col gap-8 px-4 py-8 has-[[data-slot=certificate-document]]:max-w-272">
      <div data-results-report className="mx-auto flex w-full max-w-172 flex-col gap-8">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-col gap-1">
            <h1 id={RESULTS_TITLE_ID} className="text-lg font-medium text-balance">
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
        {results.notPassedReasons.length > 0 ? <NotPassedReasons reasons={results.notPassedReasons} /> : null}

        <Step
          state={report}
          working={COPY.reportWorking}
          pending={COPY.reportPending}
          onRetry={onRetryReport}
          onReload={onReload}
        >
          {(scores) => <ReportScores scores={scores} />}
        </Step>

        <Step
          state={feedback}
          working={COPY.feedbackWorking}
          pending={COPY.feedbackPending}
          onRetry={onRetryFeedback}
          onReload={onReload}
        >
          {(written) => <ReportFeedback feedback={written} />}
        </Step>

        {endedWithoutPass ? <NextAttempt tracks={tracks} /> : null}
      </div>

      {results.status === "passed" ? certificate : null}
    </main>
  );
}

/** The challenge or the interview is still open: the results come after them. */
const OPEN_STATUSES: ReadonlySet<AssessmentResults["status"]> = new Set(["generating", "in_progress", "submitted", "interviewing"]);

const LINK =
  "font-medium text-link underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** FastAPI's stored verdict as a badge, with an icon and words; a pending grade says so in words (BR-018). */
function Verdict({ results }: { results: AssessmentResults }) {
  if (results.status === "passed") {
    return (
      <Badge className="bg-success-muted text-success">
        <CircleCheck aria-hidden="true" />
        {COPY.verdict.passed}
      </Badge>
    );
  }
  if (results.status === "not_passed" || results.status === "abandoned") {
    return (
      <Badge variant="outline">
        <CircleMinus aria-hidden="true" className="text-muted-foreground" />
        {COPY.verdict.not_passed}
      </Badge>
    );
  }
  if (results.interviewFinished) {
    return <p className="max-w-60 text-sm text-pretty text-muted-foreground sm:text-right">{COPY.verdictOpen}</p>;
  }
  return null;
}

const REASONS_TITLE_ID = "results-reasons-title";
const NEXT_TITLE_ID = "results-next-title";

/** Why it did not pass, as FastAPI says it: also when there is no score or feedback to show (BR-015). */
function NotPassedReasons({ reasons }: { reasons: NotPassedReason[] }) {
  return (
    <section
      aria-labelledby={REASONS_TITLE_ID}
      className="flex flex-col gap-1.5 rounded-lg border border-border bg-card px-4 py-3"
    >
      <h2 id={REASONS_TITLE_ID} className="text-sm font-medium">
        {COPY.notPassedTitle}
      </h2>
      <ul className="flex flex-col gap-1.5 text-sm text-pretty">
        {reasons.map((reason) => (
          <li key={reason}>{COPY.notPassedReasons[reason]}</li>
        ))}
      </ul>
    </section>
  );
}

/** The tracks in their waiting period, with the day the server says each opens (BR-014). */
function NextAttempt({ tracks }: { tracks: TrackAvailability[] }) {
  const waiting = tracks.filter((track) => track.availability === "waiting");
  if (waiting.length === 0) return null;
  return (
    <section aria-labelledby={NEXT_TITLE_ID} className="flex flex-col gap-1.5">
      <h2 id={NEXT_TITLE_ID} className="text-base font-medium">
        {COPY.nextAttempt}
      </h2>
      <ul className="flex flex-col gap-1 text-sm text-muted-foreground">
        {waiting.map((track) => (
          <li key={track.track}>
            <span translate="no">{TRACK_LABELS[track.track]}</span> reabre em {formatOpensOn(track.opensAt)}
          </li>
        ))}
      </ul>
    </section>
  );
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
