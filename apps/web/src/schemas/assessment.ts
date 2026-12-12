import { z } from "zod";

// Values mirror the API's enums (domain/value_objects): a label on screen may change, a value may not.
export const TrackSchema = z.enum(["data_engineer", "ai_engineer", "full_stack_engineer"]);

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
  /** A few rows of the visible data, in column order. */
  previewRows: z.array(z.array(z.union([z.string(), z.number(), z.null()]))),
});

/** What the challenge screen needs. Never the expected solution or the hidden tests (BR-002). */
export const ChallengeAssessmentSchema = z.object({
  id: z.uuid(),
  track: TrackSchema,
  status: AssessmentStatusSchema,
  /** When the challenge time ends, decided by the server. */
  deadline: z.iso.datetime({ offset: true }),
  statement: z.string(),
  tables: z.array(ChallengeTableSchema).min(1),
});

/** The candidate's solution: only the code. The server runs it and decides the result (BR-004). */
export const SubmitSolutionInputSchema = z.object({
    sessionId: z.uuid(),
    // Not blank; the cap only keeps a runaway paste from reaching the server.
    code: z.string().max(20_000).regex(/\S/),
});
  
/** What the browser learns from a submission: where the assessment went next, never a score. */
export const SubmissionSchema = z.object({ status: AssessmentStatusSchema });


export type Track = z.infer<typeof TrackSchema>;
export type AssessmentStatus = z.infer<typeof AssessmentStatusSchema>;
export type ChallengeTable = z.infer<typeof ChallengeTableSchema>;
export type ChallengeAssessment = z.infer<typeof ChallengeAssessmentSchema>;
export type SubmitSolutionInput = z.infer<typeof SubmitSolutionInputSchema>;
export type Submission = z.infer<typeof SubmissionSchema>;