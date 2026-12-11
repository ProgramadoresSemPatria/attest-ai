import { z } from "zod";

import { type CandidateNameRule, StoredCandidateNameSchema } from "@/schemas/candidateName";

// FastAPI `POST /api/v1/certificate/generate` (BR-008, ADR 0004): the logged-in candidate's certificate for one
// of their assessments. FastAPI decides ownership, eligibility and every score; nothing here derives them.
//
// The six summary fields are the same as `CertificateSummarySchema` in the verification BFF's
// `@/schemas/certificateVerification` (branch `feat/certificate-verification-bff`, not on main yet). Once both
// are on main, `IssuedCertificateSummarySchema` becomes an import of that one: never keep two copies.

const UTC_SECOND = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;

export const IssueCertificateInputSchema = z.object({ assessmentId: z.uuid() });

export const IssuedCertificateSummarySchema = z.strictObject({
  candidateName: StoredCandidateNameSchema,
  track: z.enum(["data_engineer", "ai_engineer", "full_stack_engineer"]),
  issuedAt: z.string().regex(UTC_SECOND),
  technicalScore: z.int().min(0).max(100),
  reasoningScore: z.int().min(0).max(100),
  independenceScore: z.int().min(0).max(100),
});

/** The certificate and its hash (the verification link's id). No salt, assessment id or record format. */
export const IssuedCertificateSchema = z.strictObject({
  certificateHash: z.string().regex(/^[0-9a-f]{64}$/),
  certificate: IssuedCertificateSummarySchema,
});

/** Why FastAPI found the assessment not eligible yet (409 `CERTIFICATE_NOT_ELIGIBLE`). */
export const NotEligibleReasonSchema = z.enum([
  "not_finished",
  "not_passed",
  "interview_not_finished",
  "report_missing",
]);

/**
 * Every answer of the issue route that is a decision about this candidate's request. An outage, a timeout,
 * an unexpected answer or a lost session is not here: those are errors, never a refusal or a certificate.
 *
 * - `issued`: this request stored the certificate (201). `existing`: it was issued before (200), same hash.
 * - `not_found`: unknown, or another account's assessment; FastAPI does not say which (BR-008).
 * - `not_eligible`: not finished as passed with its interview and report, with FastAPI's reason.
 * - `name_required`: the account has no name. `name_not_certifiable`: its saved name breaks a rule.
 */
export type CertificateIssueOutcome =
  | { status: "issued"; certificate: IssuedCertificate }
  | { status: "existing"; certificate: IssuedCertificate }
  | { status: "not_found" }
  | { status: "not_eligible"; reason: NotEligibleReason }
  | { status: "name_required" }
  | { status: "name_not_certifiable"; rule: CandidateNameRule };

export type IssueCertificateInput = z.infer<typeof IssueCertificateInputSchema>;
export type IssuedCertificateSummary = z.infer<typeof IssuedCertificateSummarySchema>;
export type IssuedCertificate = z.infer<typeof IssuedCertificateSchema>;
export type NotEligibleReason = z.infer<typeof NotEligibleReasonSchema>;
