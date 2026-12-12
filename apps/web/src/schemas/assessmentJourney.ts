import { z } from "zod";

import { TrackSchema } from "@/schemas/assessment";
import { ResultsStatusSchema } from "@/schemas/assessmentResults";

// FastAPI's answers for the steps between the start and the results (`docs/assessment-api.md`), parsed only
// as far as the BFF reads them; the rest (the submission's rows, the turns' citations beyond the snippet) is
// stripped and never forwarded. The browser-facing shapes are the interview's (`InterviewSchema`) and the outcomes below.

/** One interview turn: the open one is the last, with no answer yet. */
export const TurnAnswerSchema = z.object({
  turn: z.number().int().min(1).max(3),
  question: z.string().min(1),
  citation: z.object({ snippet: z.string() }),
  answer: z.string().nullable(),
});

/** `AssessmentOut`, as far as the interview needs it: whether a solution is in, the turns, the end. */
export const InterviewViewAnswerSchema = z.object({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  submission: z.object({}).nullable(),
  turns: z.array(TurnAnswerSchema).max(3),
  interviewFinished: z.boolean(),
});

/** `InterviewStepOut`: the assessment after the step, and the question now open, or none. */
export const InterviewStepAnswerSchema = z.object({
  assessment: InterviewViewAnswerSchema,
  question: TurnAnswerSchema.nullable(),
  interviewFinished: z.boolean(),
});

const ColumnAnswerSchema = z.strictObject({ name: z.string().min(1), sqlType: z.string().min(1) });

/** A visible table; every row has one cell per column, text or null (SQL NULL). */
const TableAnswerSchema = z
  .strictObject({
    name: z.string().min(1),
    columns: z.array(ColumnAnswerSchema).min(1),
    rows: z.array(z.array(z.string().nullable())),
  })
  .refine((table) => table.rows.every((row) => row.length === table.columns.length), "a row does not fit its columns");

/**
 * A Data Engineer part, field by field. Strict: anything else on a part (an expected solution, a hidden
 * dataset or test) is outside the contract and refused, never forwarded (BR-002). A TypeScript part is
 * refused too: Full Stack is off until the D-01 sandbox, and this screen has no editor for it.
 */
const SqlPartAnswerSchema = z.strictObject({
  kind: z.literal("sql"),
  statement: z.string(),
  starterCode: z.string(),
  tables: z.array(TableAnswerSchema).min(1),
});

/** `ChallengeOut`: the scenario and the visible parts. `seed` is read and dropped. */
export const ChallengeAnswerSchema = z.strictObject({
  seed: z.int(),
  scenario: z.string(),
  parts: z.array(SqlPartAnswerSchema).min(1),
});

/** `AssessmentOut`, as far as the challenge screen needs it: the challenge, and whether it is still open. */
export const ChallengeViewAnswerSchema = z.object({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: ResultsStatusSchema,
  challenge: ChallengeAnswerSchema,
  submission: z.object({}).nullable(),
});

/**
 * `ASSESSMENT_STEP_CONFLICT` reasons a submission can meet: other solutions stored before, the assessment
 * already ended, or another request running these solutions now.
 */
export const SubmitConflictSchema = z.enum(["already_submitted", "finished", "step_running"]);

export type ChallengeAnswer = z.infer<typeof ChallengeAnswerSchema>;
export type ChallengeViewAnswer = z.infer<typeof ChallengeViewAnswerSchema>;

export const StartAssessmentInputSchema = z.object({ track: TrackSchema });

/** The assessment FastAPI answers after generation: only its id is read; the challenge is read on its own screen. */
export const StartedAnswerSchema = z.object({ id: z.uuid() });

/**
 * The start's answer. `in_progress`: the account already has an assessment open, which is the one to go
 * to (BR-014); `waiting_period`: this track opens again at `opensAt` (BR-014). Every other refusal (track
 * unavailable, too many starts, no AI) stays an error with FastAPI's code.
 */
export type StartOutcome =
  | { status: "started"; assessmentId: string }
  | { status: "in_progress"; assessmentId: string }
  | { status: "waiting_period"; opensAt: string };

export const AbandonInputSchema = z.object({ sessionId: z.uuid() });

/** The assessment FastAPI answers after abandoning: only its status is read, `abandoned`. */
export const AbandonedAnswerSchema = z.object({ status: z.literal("abandoned") });

/**
 * The abandon's answer. `conflict`: FastAPI's `ASSESSMENT_FINISHED`, the assessment already ended (passed, not
 * passed or abandoned before) and keeps its result.
 */
export type AbandonOutcome = { status: "abandoned" } | { status: "conflict"; reason: "finished" };

export type TurnAnswer = z.infer<typeof TurnAnswerSchema>;
export type InterviewViewAnswer = z.infer<typeof InterviewViewAnswerSchema>;
