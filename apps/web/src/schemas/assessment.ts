import { z } from "zod";

import { isCertificateId } from "@/utils/certificateVerification";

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

/** One part as the candidate sees it. Never its expected solution or hidden checks (BR-002). */
export const ChallengePartSchema = z.object({
  /** 1-based, in the challenge's order; the candidate may solve the parts in any order (BR-020). */
  number: z.number().int().min(1).max(3),
  statement: z.string(),
  /** What the editor starts with: a part left as it is counts as unanswered (BR-006). */
  starterCode: z.string(),
  tables: z.array(ChallengeTableSchema).min(1),
});

/** What the challenge screen needs. Never the expected solution or the hidden tests (BR-002). */
export const ChallengeAssessmentSchema = z.object({
  id: z.uuid(),
  track: TrackSchema,
  status: AssessmentStatusSchema,
  /** When the challenge time ends, decided by the server (BR-017). */
  deadline: z.iso.datetime({ offset: true }),
  /** The scenario every part shares. */
  scenario: z.string(),
  parts: z.array(ChallengePartSchema).min(1).max(3),
});

/** A score from 0 to 100, always computed by the server (BR-007). */
export const ScoreSchema = z.number().int().min(0).max(100);

/** The report's three scores (BR-007). */
export const ReportScoresSchema = z.object({
  technical: ScoreSchema,
  reasoning: ScoreSchema,
  independence: ScoreSchema,
});

/** The feedback's four parts, as prose: never the expected solution or corrected code (BR-015). */
export const ReportFeedbackSchema = z.object({
  strengths: z.string(),
  mistakes: z.string(),
  improvements: z.string(),
  recommendations: z.string(),
});

/** The issued certificate. The link is built on the web server; null when PUBLIC_ORIGIN is not set. */
export const ReportCertificateSchema = z.object({
  id: z.string().refine(isCertificateId),
  verificationUrl: z.url().nullable(),
});

const FinishedReportFields = {
  track: TrackSchema,
  finishedAt: z.iso.datetime({ offset: true }),
  finalScore: ScoreSchema,
  scores: ReportScoresSchema,
  feedback: ReportFeedbackSchema,
};

/** Where the report is: still being graded, pending after an AI failure (BR-006), passed or not passed. */
export const ReportSchema = z.discriminatedUnion("status", [
  z.object({ status: z.literal("generating"), track: TrackSchema }),
  z.object({ status: z.literal("pending"), track: TrackSchema }),
  z.object({
    status: z.literal("passed"),
    ...FinishedReportFields,
    /** Null while the certificate is not issued yet (e.g. the candidate has not given the name it carries). */
    certificate: ReportCertificateSchema.nullable(),
  }),
  z.object({
    status: z.literal("not_passed"),
    ...FinishedReportFields,
    /** Why it did not pass, in the candidate's words: never the answer key (BR-015). */
    missingCriterion: z.string(),
    /** When a new assessment on this track opens (BR-014). */
    retryAvailableAt: z.iso.datetime({ offset: true }),
  }),
]);

/** The candidate's solution: every part's code at once (BR-020). The server runs it and decides (BR-004). */
export const SubmitSolutionInputSchema = z.object({
  sessionId: z.uuid(),
  parts: z
    .array(
      z.object({
        number: ChallengePartSchema.shape.number,
        // A blank part is allowed: it counts as unanswered (BR-006). The cap only stops a runaway paste.
        code: z.string().max(20_000),
      }),
    )
    .min(1)
    .max(3),
});

/** What the browser learns from a submission: where the assessment went next, never a score. */
export const SubmissionSchema = z.object({ status: AssessmentStatusSchema });

/** One interview question: the snippet of the candidate's code it is about, and the question (BR-006). */
export const InterviewQuestionSchema = z.object({
  /** 1-based: the interview has at most 3 questions (BR-006). */
  number: z.number().int().min(1).max(3),
  quotedCode: z.string(),
  text: z.string(),
});

/** Where the interview is: a question to answer, or finished, with the report next. */
export const InterviewSchema = z.discriminatedUnion("status", [
  z.object({ status: z.literal("question"), track: TrackSchema, question: InterviewQuestionSchema }),
  z.object({ status: z.literal("finished"), track: TrackSchema }),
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
export type ChallengeAssessment = z.infer<typeof ChallengeAssessmentSchema>;
export type ReportScores = z.infer<typeof ReportScoresSchema>;
export type ReportFeedback = z.infer<typeof ReportFeedbackSchema>;
export type ReportCertificate = z.infer<typeof ReportCertificateSchema>;
export type Report = z.infer<typeof ReportSchema>;
export type SubmitSolutionInput = z.infer<typeof SubmitSolutionInputSchema>;
export type Submission = z.infer<typeof SubmissionSchema>;
//interview
export type InterviewQuestion = z.infer<typeof InterviewQuestionSchema>;
export type Interview = z.infer<typeof InterviewSchema>;
export type AnswerQuestionInput = z.infer<typeof AnswerQuestionInputSchema>;