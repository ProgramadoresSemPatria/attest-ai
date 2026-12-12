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

/** One part of the challenge: its statement, the query the editor starts with, and its visible tables. */
export const ChallengePartSchema = z.object({
  /** 1-based, in the order the solutions are sent. */
  number: z.int().min(1),
  statement: z.string(),
  starterCode: z.string(),
  tables: z.array(ChallengeTableSchema).min(1),
});

/**
 * What the challenge screen needs, from FastAPI's stored assessment. Never the expected solution or the
 * hidden tests (BR-002). `open`: the challenge to solve; `submitted`: the solution is in, the interview is
 * next; `ended`: the assessment already ended (abandoned, passed or not passed), the results are next.
 */
export const ChallengeSchema = z.discriminatedUnion("status", [
  z.object({
    status: z.literal("open"),
    id: z.uuid(),
    track: TrackSchema,
    scenario: z.string(),
    parts: z.array(ChallengePartSchema).min(1),
  }),
  z.object({ status: z.literal("submitted"), id: z.uuid(), track: TrackSchema }),
  z.object({ status: z.literal("ended"), id: z.uuid(), track: TrackSchema }),
]);

/** FastAPI's limits on a solution: one per part, in part order, none blank, each at most this long. */
export const SOLUTION_MAX_CHARS = 20_000;
export const SOLUTIONS_MAX = 5;

/** The candidate's solutions: only the code, one query per part. The server runs them and decides (BR-004). */
export const SubmitSolutionInputSchema = z.object({
  sessionId: z.uuid(),
  solutions: z
    .array(z.string().max(SOLUTION_MAX_CHARS).regex(/\S/))
    .min(1)
    .max(SOLUTIONS_MAX),
});

/**
 * Where the submission left the assessment: never a score. `submitted`: the solutions are stored (the
 * first question too, or not yet when the AI failed: the interview then waits for it); `already_submitted`:
 * other solutions were stored before, and the interview goes on with those; `finished`: the assessment
 * already ended; `running`: another request is running these solutions, so the same call is made again.
 */
export type SubmitOutcome =
  | { status: "submitted" }
  | { status: "already_submitted" }
  | { status: "finished" }
  | { status: "running" };

/** One interview question: the snippet of the candidate's code it is about, and the question (BR-006). */
export const InterviewQuestionSchema = z.object({
  /** 1-based: the interview has at most 3 questions (BR-006). */
  number: z.number().int().min(1).max(3),
  quotedCode: z.string(),
  text: z.string(),
});

/**
 * Where the interview is, as FastAPI stored it: a question to answer; finished (it takes no more answers,
 * the results are next; also an assessment that ended before, such as an abandoned one); waiting (the
 * solution is in but no question is open, after the AI failed to write one: `askQuestion` asks again); or
 * not submitted yet (the challenge comes first).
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
export type ChallengePart = z.infer<typeof ChallengePartSchema>;
export type Challenge = z.infer<typeof ChallengeSchema>;
export type OpenChallenge = Extract<Challenge, { status: "open" }>;
export type SubmitSolutionInput = z.infer<typeof SubmitSolutionInputSchema>;
//interview
export type InterviewQuestion = z.infer<typeof InterviewQuestionSchema>;
export type Interview = z.infer<typeof InterviewSchema>;
export type AnswerQuestionInput = z.infer<typeof AnswerQuestionInputSchema>;