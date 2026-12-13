import { z } from "zod";

// Values mirror the API's enums (domain/value_objects): a label on screen may change, a value may not.
export const TrackSchema = z.enum(["data_engineer", "ai_engineer", "full_stack_engineer"]);

/** The eight statuses FastAPI stores (docs/assessment-api.md, "Statuses"). The web never derives a pass from scores. */
export const AssessmentStatusSchema = z.enum([
  "generating",
  "in_progress",
  "submitted",
  "interviewing",
  "pending",
  "passed",
  "not_passed",
  "abandoned",
]);

export const TableColumnSchema = z.object({ name: z.string(), type: z.string() });

export const ChallengeTableSchema = z.object({
  name: z.string(),
  columns: z.array(TableColumnSchema).min(1),
  /** The visible data, in column order: each cell as text in its column type's literal form, null for NULL. */
  previewRows: z.array(z.array(z.string().nullable())),
});

/** A read-only file a code part comes with: a module it builds on, or one of its visible tests. */
export const SourceFileSchema = z.object({ path: z.string(), content: z.string() });

const PartBase = {
  /** 1-based, in the order the codes are sent. */
  number: z.int().min(1),
  statement: z.string(),
  starterCode: z.string(),
};

/**
 * One part of the challenge, by the language it is solved in: SQL on visible tables (Data Engineer), or a
 * TypeScript (Full Stack) or Python (AI Engineer) module with read-only files and visible tests.
 */
export const ChallengePartSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("sql"), ...PartBase, tables: z.array(ChallengeTableSchema).min(1) }),
  z.object({
    kind: z.enum(["typescript", "python"]),
    ...PartBase,
    files: z.array(SourceFileSchema),
    visibleTests: z.array(SourceFileSchema),
  }),
]);

/**
 * What the challenge screen needs, from FastAPI's stored assessment. Never the expected solution or the
 * hidden tests (BR-002). `open`: the challenge to solve, until `deadline`, which only FastAPI sets (BR-017);
 * `generating`: not written yet; `submitted`: the codes are in, the interview is next; `ended`: the interview
 * is over or the assessment ended (pending grade, passed, not passed, abandoned), the results are next.
 */
export const ChallengeSchema = z.discriminatedUnion("status", [
  z.object({
    status: z.literal("open"),
    id: z.uuid(),
    track: TrackSchema,
    deadline: z.iso.datetime({ offset: true }).nullable(),
    scenario: z.string(),
    parts: z.array(ChallengePartSchema).min(1),
  }),
  z.object({ status: z.literal("generating"), id: z.uuid(), track: TrackSchema }),
  z.object({ status: z.literal("submitted"), id: z.uuid(), track: TrackSchema }),
  z.object({ status: z.literal("ended"), id: z.uuid(), track: TrackSchema }),
]);

/** FastAPI's limits on a submission: one code per part, in part order, each at most this long. */
export const SOLUTION_MAX_CHARS = 300_000;
export const SOLUTIONS_MAX = 5;

/** FastAPI's limits on the telemetry (`docs/assessment-api.md`): within them, nothing is dropped. */
export const PASTED_SNIPPETS_MAX = 20;
export const PASTED_SNIPPET_MAX_CHARS = 2_000;
export const TELEMETRY_COUNT_MAX = 100_000;
export const TIME_SPENT_MAX_SECONDS = 7 * 24 * 3600;

/**
 * What the browser recorded while the challenge was open (BR-005): how many times text was pasted into an
 * editor and what, how many times the page was left, and the time since it was first opened. Forgeable: it
 * steers the interview toward the pasted snippets and never fails a candidate on its own.
 */
export const ChallengeTelemetrySchema = z.object({
  pasteCount: z.int().min(0).max(TELEMETRY_COUNT_MAX),
  pastedSnippets: z.array(z.string().max(PASTED_SNIPPET_MAX_CHARS)).max(PASTED_SNIPPETS_MAX),
  tabSwitches: z.int().min(0).max(TELEMETRY_COUNT_MAX),
  timeSpentSeconds: z.int().min(0).max(TIME_SPENT_MAX_SECONDS),
});

/**
 * The candidate's codes: one per part, in part order. A part left blank, or as its starter code, is sent as it
 * is: FastAPI counts it unanswered. The server runs them and decides (BR-004).
 */
export const SubmitSolutionInputSchema = z.object({
  sessionId: z.uuid(),
  solutions: z.array(z.string().max(SOLUTION_MAX_CHARS)).min(1).max(SOLUTIONS_MAX),
  // Malformed telemetry is dropped, never a reason to refuse the submission (BR-005).
  telemetry: ChallengeTelemetrySchema.optional().catch(undefined),
});

/**
 * Where the submission left the assessment: never a score. `submitted`: the codes are stored and the
 * interview is next (its first question too, or not yet when no AI answered: the interview then asks again);
 * `already_submitted`: other codes were stored before, and the interview goes on with those; `finished`: the
 * assessment ended (no part answered, past the deadline and its grace, or ended before), the results are next;
 * `running`: another request is running these codes, so the same call is made again.
 */
export type SubmitOutcome =
  | { status: "submitted" }
  | { status: "already_submitted" }
  | { status: "finished" }
  | { status: "running" };

/** Running one part on its visible data or tests, without submitting (BR-019). */
export const RunPartInputSchema = z.object({
  sessionId: z.uuid(),
  part: z.int().min(1).max(3),
  code: z.string().max(SOLUTION_MAX_CHARS),
});

/** A cell of a query's result, as FastAPI answers it. */
export const ResultCellSchema = z.union([z.string(), z.number(), z.boolean(), z.null()]);

/**
 * What a run shows: whether the visible checks passed, the error, and for SQL the first rows of the result
 * (`truncated` when there were more). Only the visible data or tests: never a hidden test (BR-002).
 */
export const PartRunSchema = z.strictObject({
  visiblePass: z.boolean(),
  error: z.string().nullable(),
  rows: z.array(z.array(ResultCellSchema)).nullable(),
  truncated: z.boolean(),
});

/**
 * One interview question (BR-006): the part it is about, and the snippet of the candidate's code it cites.
 * A prepared question, asked when no AI answered, cites no code: `quotedCode` is null.
 */
export const InterviewQuestionSchema = z.object({
  /** 1-based: the interview has at most 3 questions (BR-006). */
  number: z.number().int().min(1).max(3),
  /** How many questions the interview has: 2 or 3, fixed by the answered parts. */
  total: z.number().int().min(1).max(3),
  part: z.int().min(1),
  quotedCode: z.string().nullable(),
  text: z.string(),
});

/**
 * Where the interview is, as FastAPI stored it: a question to answer; finished (it takes no more answers,
 * the results are next; also an assessment that ended before, such as an abandoned one); waiting (the
 * codes are in but no question is open, after no AI answered: `askQuestion` asks again); or not submitted yet
 * (the challenge comes first).
 */
export const InterviewSchema = z.discriminatedUnion("status", [
  z.object({ status: z.literal("question"), track: TrackSchema, question: InterviewQuestionSchema }),
  z.object({ status: z.literal("finished"), track: TrackSchema }),
  z.object({ status: z.literal("waiting"), track: TrackSchema }),
  z.object({ status: z.literal("not_submitted"), track: TrackSchema }),
]);

/** The candidate's answer to one question: only text. The server decides the next question or the end (BR-006). */
export const AnswerQuestionInputSchema = z.object({
  sessionId: z.uuid(),
  /** The question being answered: a retry of an answer the server already took is refused, never recorded twice. */
  number: InterviewQuestionSchema.shape.number,
  answer: z.string().max(4_000).regex(/\S/),
});

export type Track = z.infer<typeof TrackSchema>;
export type AssessmentStatus = z.infer<typeof AssessmentStatusSchema>;
export type ChallengeTable = z.infer<typeof ChallengeTableSchema>;
export type SourceFile = z.infer<typeof SourceFileSchema>;
export type ChallengePart = z.infer<typeof ChallengePartSchema>;
export type Challenge = z.infer<typeof ChallengeSchema>;
export type OpenChallenge = Extract<Challenge, { status: "open" }>;
export type SubmitSolutionInput = z.infer<typeof SubmitSolutionInputSchema>;
export type ChallengeTelemetry = z.infer<typeof ChallengeTelemetrySchema>;
export type RunPartInput = z.infer<typeof RunPartInputSchema>;
export type PartRun = z.infer<typeof PartRunSchema>;
export type ResultCell = z.infer<typeof ResultCellSchema>;
//interview
export type InterviewQuestion = z.infer<typeof InterviewQuestionSchema>;
export type Interview = z.infer<typeof InterviewSchema>;
export type AnswerQuestionInput = z.infer<typeof AnswerQuestionInputSchema>;