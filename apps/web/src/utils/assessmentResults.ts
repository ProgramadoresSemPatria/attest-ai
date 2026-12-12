import type {
  AssessmentResults,
  Feedback,
  FeedbackOutcome,
  ReportOutcome,
  ReportScores,
} from "@/schemas/assessmentResults";
import { getErrorMessage } from "@/utils/errorMessage";

/**
 * Where one step of the results (the report, then the feedback) stands, from what FastAPI stored and the
 * request that asks it to produce the step. Never decides a pass or eligibility: that is FastAPI's (BR-007, BR-008).
 *
 * - `ready`: FastAPI's stored value. `working`: the request is running.
 * - `pending`: no AI provider answered (503) or the call timed out (504): the assessment stays pending and
 *   asking again resumes it (BR-006). `failed`: any other error, with its message; also asking again.
 * - `changed`: FastAPI says the assessment is no longer at this step: reload the results. Another request
 *   still holding the step (`step_running`) is `pending` instead: asking again shortly reads its result.
 * - `none`: nothing to show and nothing to ask (an abandoned assessment, or the interview still open).
 */
export type StepState<T> =
  | { kind: "ready"; value: T }
  | { kind: "working" }
  | { kind: "pending" }
  | { kind: "failed"; message: string }
  | { kind: "changed" }
  | { kind: "none" };

export type StepRequest<O> = { data: O | undefined; error: unknown; isFetching: boolean };

/** Whether FastAPI should be asked to grade now: the interview ended and the grade is pending (BR-018). */
export function needsReport(results: AssessmentResults): boolean {
  return results.status === "pending" && results.report === null;
}

/**
 * Whether to ask for the feedback: a grade stored (or just produced), no feedback yet. Feedback still works
 * after the assessment ended, since the grade, not the feedback, ends it (BR-007, BR-015).
 */
export function needsFeedback(results: AssessmentResults, report: ReportScores | null): boolean {
  return results.status !== "abandoned" && report !== null && results.feedback === null;
}

export function reportState(
  results: AssessmentResults,
  request: StepRequest<ReportOutcome>,
): StepState<ReportScores> {
  if (results.report !== null) return { kind: "ready", value: results.report };
  if (!needsReport(results)) return { kind: "none" };
  return requestState(request, (outcome) => (outcome.status === "ready" ? outcome.report : outcome.reason));
}

export function feedbackState(
  results: AssessmentResults,
  report: ReportScores | null,
  request: StepRequest<FeedbackOutcome>,
): StepState<Feedback> {
  if (results.feedback !== null) return { kind: "ready", value: results.feedback };
  if (!needsFeedback(results, report)) return { kind: "none" };
  return requestState(request, (outcome) => (outcome.status === "ready" ? outcome.feedback : outcome.reason));
}

/** `read` gives the ready value, or the step conflict's reason as a string. */
function requestState<O, T extends object>(request: StepRequest<O>, read: (outcome: O) => T | string): StepState<T> {
  if (request.data !== undefined) {
    const value = read(request.data);
    if (typeof value !== "string") return { kind: "ready", value };
    return value === "step_running" ? { kind: "pending" } : { kind: "changed" };
  }
  if (request.isFetching) return { kind: "working" };
  if (request.error) {
    const status = httpStatus(request.error);
    if (status === 503 || status === 504) return { kind: "pending" };
    return { kind: "failed", message: getErrorMessage(request.error) };
  }
  return { kind: "working" };
}

/** The HTTP status tRPC puts on a client error, or null. */
export function httpStatus(error: unknown): number | null {
  if (typeof error !== "object" || error === null || !("data" in error)) return null;
  const { data } = error;
  if (typeof data !== "object" || data === null || !("httpStatus" in data)) return null;
  return typeof data.httpStatus === "number" ? data.httpStatus : null;
}

const STARTED_ON = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "UTC" });

/** `2026-12-08T14:03:07.123Z` → `08/12/2026`, in UTC like the certificate's date. */
export function formatStartDate(createdAt: string): string {
  return STARTED_ON.format(new Date(createdAt));
}

/**
 * Items paired with a React key from their own content, `#n` added for a repeat: FastAPI gives feedback
 * points no id, and two identical points must still get distinct keys.
 */
export function keyedByContent<T>(items: readonly T[], content: (item: T) => string): Array<{ key: string; item: T }> {
  const seen = new Map<string, number>();
  return items.map((item) => {
    const text = content(item);
    const count = seen.get(text) ?? 0;
    seen.set(text, count + 1);
    return { key: count === 0 ? text : `${text}#${String(count)}`, item };
  });
}
