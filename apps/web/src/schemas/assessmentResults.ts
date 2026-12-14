import { z } from "zod";

import { TrackSchema } from "@/schemas/assessment";
import { ScoreSchema } from "@/schemas/certificateVerification";

// The candidate's own results: FastAPI `GET /api/v1/assessment/{id}`, `POST /assessment/{id}/report` and
// `POST /assessment/{id}/feedback` (BR-006, BR-007, BR-015, BR-018). Owner-only and private: nothing here is
// public (BR-009). FastAPI answers these routes in snake_case; the BFF hands the browser camelCase.
//
// The contract is `docs/assessment-api.md`; FastAPI's side is `apps/api/src/presentation/schemas/assessment.py`.

/** FastAPI's `AssessmentStatus`: the eight values it stores. Whether one passed is FastAPI's (BR-007), never ours. */
export const ResultsStatusSchema = z.enum([
  "generating",
  "in_progress",
  "submitted",
  "interviewing",
  "pending",
  "passed",
  "not_passed",
  "abandoned",
]);

/** Why FastAPI ended it as not passed (its `NotPassedReason`): decided there, only shown here (BR-007, BR-015). */
export const NotPassedReasonSchema = z.enum([
  "time_over",
  "nothing_answered",
  "few_solved_parts",
  "low_reasoning",
  "low_final_score",
]);

/** The stored grade (BR-007): the three scores, the weighted final score and FastAPI's pass, as stored. */
export const ReportScoresSchema = z.strictObject({
  technicalScore: ScoreSchema,
  reasoningScore: ScoreSchema,
  independenceScore: ScoreSchema,
  finalScore: ScoreSchema,
  passed: z.boolean(),
});

/** FastAPI's report as it answers it, renamed for the browser. */
export const ReportAnswerSchema = z
  .strictObject({
    technical_score: ScoreSchema,
    reasoning_score: ScoreSchema,
    independence_score: ScoreSchema,
    final_score: ScoreSchema,
    passed: z.boolean(),
  })
  .transform(
    (report): ReportScores => ({
      technicalScore: report.technical_score,
      reasoningScore: report.reasoning_score,
      independenceScore: report.independence_score,
      finalScore: report.final_score,
      passed: report.passed,
    }),
  );

export const FeedbackPointSchema = z.strictObject({ text: z.string().min(1), evidence: z.string() });

/** The four parts of BR-015, each tied to the candidate's own code and answers; never the answer key. */
export const FeedbackSchema = z.strictObject({
  strengths: z.array(FeedbackPointSchema),
  mistakes: z.array(FeedbackPointSchema),
  improvements: z.array(FeedbackPointSchema),
  recommendations: z.array(z.string().min(1)),
});

const Timestamp = z.iso.datetime({ offset: true });

/**
 * What the results page reads of FastAPI's assessment view. Deliberately not strict: the view also carries
 * the challenge, the submission and the interview turns, which this page does not show, so zod drops them
 * here and they never reach the browser. The parts it does read are strict.
 */
export const AssessmentViewAnswerSchema = z.object({
  id: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  started_at: Timestamp,
  ended_at: Timestamp.nullable(),
  not_passed_reasons: z.array(NotPassedReasonSchema),
  interview_finished: z.boolean(),
  report: ReportAnswerSchema.nullable(),
  feedback: FeedbackSchema.nullable(),
});

/** What the BFF hands the browser: exactly these fields, copied one by one. */
export const AssessmentResultsSchema = z.strictObject({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  createdAt: Timestamp,
  notPassedReasons: z.array(NotPassedReasonSchema),
  interviewFinished: z.boolean(),
  report: ReportScoresSchema.nullable(),
  feedback: FeedbackSchema.nullable(),
});

export const ResultsInputSchema = z.object({ sessionId: z.uuid() });

/**
 * FastAPI's `ASSESSMENT_STEP_CONFLICT` reasons (`ERROR_CODES.ASSESSMENT_STEP_CONFLICT`) a report or feedback
 * request can meet. `step_running`: another request holds this step (a second tab, a retry); asking again
 * shortly reads what it stored.
 */
export const ReportConflictSchema = z.enum(["interview_not_finished", "report_missing", "step_running"]);
export const FeedbackConflictSchema = z.enum(["report_missing", "finished", "step_running"]);

/** Asking for the report: FastAPI's scores, or the step the assessment is not at. An outage is an error. */
export type ReportOutcome =
  | { status: "ready"; report: ReportScores }
  | { status: "conflict"; reason: ReportConflict };

export type FeedbackOutcome =
  | { status: "ready"; feedback: Feedback }
  | { status: "conflict"; reason: FeedbackConflict };

export type ResultsStatus = z.infer<typeof ResultsStatusSchema>;
export type NotPassedReason = z.infer<typeof NotPassedReasonSchema>;
export type ReportScores = z.infer<typeof ReportScoresSchema>;
export type FeedbackPoint = z.infer<typeof FeedbackPointSchema>;
export type Feedback = z.infer<typeof FeedbackSchema>;
export type AssessmentViewAnswer = z.infer<typeof AssessmentViewAnswerSchema>;
export type AssessmentResults = z.infer<typeof AssessmentResultsSchema>;
export type ResultsInput = z.infer<typeof ResultsInputSchema>;
export type ReportConflict = z.infer<typeof ReportConflictSchema>;
export type FeedbackConflict = z.infer<typeof FeedbackConflictSchema>;
