import { z } from "zod";

// FastAPI's public certificate verification answer (BR-009, ADR 0004): `GET /api/v1/certificate/{hash}`.
// Strict on purpose: a field the API does not promise (a salt, an assessment id, an e-mail) fails the
// parse instead of being dropped quietly, and a failed parse never becomes a valid certificate.

export const TRACKS = ["data_engineer", "ai_engineer", "full_stack_engineer"] as const;
export const TrackSchema = z.enum(TRACKS);
export type Track = z.infer<typeof TrackSchema>;

// The API's own limits (`apps/api/src/domain/policies/certificate_record.py`).
const NAME_MAX_CODE_POINTS = 120;
const YEAR_MIN = 2000;
const YEAR_MAX = 9999;
// U+0000 to U+001F and U+007F to U+009F, the fixed set the API refuses in a name.
const CONTROL_CHARACTER = /[\u0000-\u001f\u007f-\u009f]/;
// Whole UTC seconds, written with `Z`: the only form the API sends.
const UTC_SECOND = /^(\d{4})-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;

export const CandidateNameSchema = z
  .string()
  .min(1)
  .refine((name) => [...name].length <= NAME_MAX_CODE_POINTS, "name too long")
  .refine((name) => name.isWellFormed(), "name not well formed")
  .refine((name) => !CONTROL_CHARACTER.test(name), "name has a control character");

export const IssuedAtSchema = z.string().refine(isUtcSecond, "not a UTC timestamp in whole seconds");

export const ScoreSchema = z.int().min(0).max(100);

export const CertificateSummarySchema = z.strictObject({
  candidateName: CandidateNameSchema,
  track: TrackSchema,
  issuedAt: IssuedAtSchema,
  technicalScore: ScoreSchema,
  reasoningScore: ScoreSchema,
  independenceScore: ScoreSchema,
});
export type CertificateSummary = z.infer<typeof CertificateSummarySchema>;

export const CertificateVerificationResponseSchema = z.discriminatedUnion("status", [
  z.strictObject({ status: z.literal("valid"), certificate: CertificateSummarySchema }),
  z.strictObject({ status: z.literal("invalid") }),
]);
export type CertificateVerificationResponse = z.infer<typeof CertificateVerificationResponseSchema>;

/**
 * What the BFF tells the verification page. `not_found` covers an unknown identifier and one that is not 64
 * lowercase hex characters, as the API does (ADR 0004). `unavailable` is any answer that cannot be trusted
 * (FastAPI down, slow, failing or answering an unexpected shape): it never says anything about the certificate.
 */
export type CertificateVerificationResult =
  | { status: "valid"; certificate: CertificateSummary }
  | { status: "invalid" }
  | { status: "not_found" }
  | { status: "unavailable" };

function isUtcSecond(value: string): boolean {
  const match = UTC_SECOND.exec(value);
  if (!match) return false;
  const year = Number(match[1]);
  if (year < YEAR_MIN || year > YEAR_MAX) return false;
  // Round-trips only when every part is in range: refuses 2026-02-30, 24:00:00 and the like.
  const time = Date.parse(value);
  return Number.isFinite(time) && new Date(time).toISOString() === `${value.slice(0, -1)}.000Z`;
}
