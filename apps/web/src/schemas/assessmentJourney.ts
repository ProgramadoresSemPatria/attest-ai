import { z } from "zod";

import { AssessmentStatusSchema, TrackSchema } from "@/schemas/assessment";

// FastAPI's snake_case answers for the steps between the start and the results (`docs/assessment-api.md`),
// parsed only as far as the BFF reads them. What a step shows is strict (a part, a turn, a run), so a field
// outside the contract is refused, never forwarded; the rest of the assessment (the submission's codes and
// test counts, the report, the feedback) is stripped here. The browser-facing shapes are in `assessment.ts`.

const Timestamp = z.iso.datetime({ offset: true });

const CitationAnswerSchema = z.strictObject({
  line_start: z.int().min(1),
  line_end: z.int().min(1),
  snippet: z.string(),
});

/** One interview turn: the open one is the last, with no answer yet. A prepared question cites no code. */
export const TurnAnswerSchema = z.strictObject({
  turn: z.int().min(1).max(3),
  part: z.int().min(1),
  question: z.string().min(1),
  source: z.enum(["ai", "prepared"]),
  citation: CitationAnswerSchema.nullable(),
  answer: z.string().nullable(),
});

const ColumnAnswerSchema = z.strictObject({ name: z.string().min(1), sql_type: z.string().min(1) });

/** A visible table; every row has one cell per column, text or null (SQL NULL). */
const TableAnswerSchema = z
  .strictObject({
    name: z.string().min(1),
    columns: z.array(ColumnAnswerSchema).min(1),
    rows: z.array(z.array(z.string().nullable())),
  })
  .refine((table) => table.rows.every((row) => row.length === table.columns.length), "a row does not fit its columns");

const SourceAnswerSchema = z.strictObject({ path: z.string().min(1), content: z.string() });

/**
 * A part, field by field, by its kind. Strict: anything else on a part (an expected solution, a hidden dataset
 * or test, a prepared question) is outside the contract and refused, never forwarded (BR-002).
 */
const PartAnswerSchema = z.discriminatedUnion("kind", [
  z.strictObject({
    kind: z.literal("sql"),
    statement: z.string(),
    starter_code: z.string(),
    tables: z.array(TableAnswerSchema).min(1),
  }),
  z.strictObject({
    kind: z.enum(["typescript", "python"]),
    statement: z.string(),
    starter_code: z.string(),
    files: z.array(SourceAnswerSchema),
    visible_tests: z.array(SourceAnswerSchema),
  }),
]);

/** `AssessmentOut`, as far as the challenge and interview screens need it. */
export const AssessmentAnswerSchema = z.object({
  id: z.uuid(),
  track: TrackSchema,
  status: AssessmentStatusSchema,
  started_at: Timestamp,
  deadline: Timestamp.nullable(),
  ended_at: Timestamp.nullable(),
  scenario: z.string().nullable(),
  parts: z.array(PartAnswerSchema).max(3),
  /** Read only for whether it exists: its codes and test counts never reach these screens. */
  submission: z.object({}).nullable(),
  turns: z.array(TurnAnswerSchema).max(3),
  questions_total: z.int().min(0).max(3),
  interview_finished: z.boolean(),
});

/** `InterviewStepOut`: the assessment after the step, and the question now open, or none. */
export const InterviewStepAnswerSchema = z.object({
  assessment: AssessmentAnswerSchema,
  question: TurnAnswerSchema.nullable(),
  interview_finished: z.boolean(),
});

/** `ExecuteOut`: one part run on its visible data or tests. */
export const ExecuteAnswerSchema = z.strictObject({
  visible_pass: z.boolean(),
  error: z.string().nullable(),
  rows: z.array(z.array(z.union([z.string(), z.number(), z.boolean(), z.null()]))).max(100).nullable(),
  truncated: z.boolean(),
});

/**
 * `ASSESSMENT_STEP_CONFLICT` reasons a submission can meet: other codes stored before, or another request
 * running these codes now. An assessment that ended answers `ASSESSMENT_FINISHED` instead.
 */
export const SubmitConflictSchema = z.enum(["already_submitted", "step_running"]);

export type AssessmentAnswer = z.infer<typeof AssessmentAnswerSchema>;
export type TurnAnswer = z.infer<typeof TurnAnswerSchema>;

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
