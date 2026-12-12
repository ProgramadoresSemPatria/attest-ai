import { z } from "zod";

import { TrackSchema } from "@/schemas/assessment";
import { ResultsStatusSchema } from "@/schemas/assessmentResults";

// FastAPI's answers for the steps between the start and the results (`docs/assessment-api.md`), parsed only
// as far as the BFF reads them; the rest (the challenge, the submission's rows) is stripped and never
// forwarded. The browser-facing shapes are the interview's (`InterviewSchema`) and the outcomes below.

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

export const StartAssessmentInputSchema = z.object({ track: TrackSchema });

/** `AssessmentOut` after generation: only its id is read; the challenge is read on its own screen. */
export const StartedAnswerSchema = z.object({ assessmentId: z.uuid() });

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

/** `AssessmentOut` after abandoning: its status, `abandoned`. */
export const AbandonedAnswerSchema = z.object({ status: z.literal("abandoned") });

/** Abandon refused because the assessment already ended (passed or not passed): it keeps its result. */
export const AbandonConflictSchema = z.enum(["finished"]);

export type AbandonOutcome = { status: "abandoned" } | { status: "conflict"; reason: z.infer<typeof AbandonConflictSchema> };

export type TurnAnswer = z.infer<typeof TurnAnswerSchema>;
export type InterviewViewAnswer = z.infer<typeof InterviewViewAnswerSchema>;
