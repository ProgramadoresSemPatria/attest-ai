import { z } from "zod";

import { TrackSchema } from "@/schemas/assessment";
import { ScoreSchema } from "@/schemas/certificateVerification";

// The candidate's own results: FastAPI `GET /api/v1/assessment/{id}`, `POST /assessment/report` and
// `POST /assessment/feedback` (BR-006, BR-007, BR-015). Owner-only and private: nothing here is public (BR-009).
//
// PROVISIONAL: shaped on the assessment lifecycle contract of branch `feat/ai-integration` (dd5a284), not on
// main yet. When it lands, check these against its `presentation/schemas/assessment.py`.

/** FastAPI's `AssessmentStatus`: the four values it stores. Whether one passed is FastAPI's (D-03), never ours. */
export const ResultsStatusSchema = z.enum(["in_progress", "passed", "not_passed", "abandoned"]);

/** The report's three validated scores (BR-007). No final score, weight or pass: D-03 is open. */
export const ReportScoresSchema = z.strictObject({
  technicalScore: ScoreSchema,
  reasoningScore: ScoreSchema,
  independenceScore: ScoreSchema,
});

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
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  createdAt: Timestamp,
  endedAt: Timestamp.nullable(),
  interviewFinished: z.boolean(),
  report: ReportScoresSchema.nullable(),
  feedback: FeedbackSchema.nullable(),
});

/** What the BFF hands the browser: exactly these fields, copied one by one. */
export const AssessmentResultsSchema = z.strictObject({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  createdAt: Timestamp,
  interviewFinished: z.boolean(),
  report: ReportScoresSchema.nullable(),
  feedback: FeedbackSchema.nullable(),
});

export const ResultsInputSchema = z.object({ sessionId: z.uuid() });

/**
 * FastAPI's `ASSESSMENT_STEP_CONFLICT` reasons a report or feedback request can meet. Until branch
 * `feat/ai-integration` adds the code to `ERROR_CODES`, it is named here.
 */
export const STEP_CONFLICT_CODE = "ASSESSMENT_STEP_CONFLICT";
// `step_running`: another request holds this step (a second tab, a retry); asking again shortly reads what
// it stored. Added on feat/ai-integration after dd5a284 (d343471).
export const ReportConflictSchema = z.enum(["interview_not_finished", "finished", "step_running"]);
export const FeedbackConflictSchema = z.enum(["report_missing", "finished", "step_running"]);

/** Asking for the report: FastAPI's scores, or the step the assessment is not at. An outage is an error. */
export type ReportOutcome =
  | { status: "ready"; report: ReportScores }
  | { status: "conflict"; reason: ReportConflict };

export type FeedbackOutcome =
  | { status: "ready"; feedback: Feedback }
  | { status: "conflict"; reason: FeedbackConflict };

export type ResultsStatus = z.infer<typeof ResultsStatusSchema>;
export type ReportScores = z.infer<typeof ReportScoresSchema>;
export type FeedbackPoint = z.infer<typeof FeedbackPointSchema>;
export type Feedback = z.infer<typeof FeedbackSchema>;
export type AssessmentViewAnswer = z.infer<typeof AssessmentViewAnswerSchema>;
export type AssessmentResults = z.infer<typeof AssessmentResultsSchema>;
export type ResultsInput = z.infer<typeof ResultsInputSchema>;
export type ReportConflict = z.infer<typeof ReportConflictSchema>;
export type FeedbackConflict = z.infer<typeof FeedbackConflictSchema>;
