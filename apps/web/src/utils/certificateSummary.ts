/**
 * Display helpers for a certificate's public summary (BR-009): the track's name, the issue date and the
 * score bounds. Presentation only: they never decide whether a certificate is valid.
 */

/** Track names stay in English on every screen (docs/frontend-plan.md glossary). */
export const TRACK_LABELS = {
  data_engineer: "Data Engineer",
  ai_engineer: "AI Engineer",
  full_stack_engineer: "Full Stack Engineer",
} as const;

export type CertificateTrack = keyof typeof TRACK_LABELS;

/**
 * What the verification page renders: its input, not a second API contract. The BFF's
 * `verifyCertificate` owns the contract and its zod schemas. Once the BFF exports its result type,
 * either alias these two types to it or keep them and add a compile-time check that the BFF's type is
 * assignable to `CertificateVerificationViewResult`; never keep two hand-written copies that can drift.
 * `toViewResult` stays either way: it is the page's own fail-closed allowlist, not the BFF's validation.
 */
export type CertificateSummary = {
  candidateName: string;
  track: CertificateTrack;
  /** UTC timestamp, e.g. `2026-12-08T14:03:07Z`. */
  issuedAt: string;
  technicalScore: number;
  reasoningScore: number;
  independenceScore: number;
};

export type CertificateVerificationViewResult =
  | { status: "valid"; certificate: CertificateSummary }
  | { status: "invalid" }
  | { status: "not_found" }
  | { status: "unavailable" };

const UNAVAILABLE = { status: "unavailable" } as const satisfies CertificateVerificationViewResult;

export const SCORE_MIN = 0;
export const SCORE_MAX = 100;

export function isCertificateTrack(value: unknown): value is CertificateTrack {
  return typeof value === "string" && Object.hasOwn(TRACK_LABELS, value);
}

/** A whole number from 0 to 100, the only score the page shows. */
export function isCertificateScore(value: unknown): value is number {
  return Number.isInteger(value) && (value as number) >= SCORE_MIN && (value as number) <= SCORE_MAX;
}

// A UTC instant with an explicit `Z` or offset: a bare local time would be read in the server's time zone.
const UTC_TIMESTAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/;

export function isIssuedAt(value: unknown): value is string {
  return typeof value === "string" && UTC_TIMESTAMP.test(value) && Number.isFinite(Date.parse(value));
}

const ISSUE_DATE = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  // The date in UTC, the time zone the certificate records: the same on every server and every reader.
  timeZone: "UTC",
});

/** `2026-12-08T14:03:07Z` → `08/12/2026`. Throws on a value `isIssuedAt` refuses. */
export function formatIssueDate(issuedAt: string): string {
  if (!isIssuedAt(issuedAt)) throw new Error("issuedAt must be a UTC timestamp.");
  return ISSUE_DATE.format(new Date(issuedAt));
}

/**
 * Keeps only what the page may show: the status, and for a valid certificate the six BR-009 fields copied
 * one by one. Anything else on the answer (salt, assessment id, hash, feedback) is dropped here.
 */
export function toViewResult(answer: unknown): CertificateVerificationViewResult {
  if (typeof answer !== "object" || answer === null) return UNAVAILABLE;
  const { status } = answer as { status?: unknown };
  if (status === "invalid" || status === "not_found" || status === "unavailable") return { status };
  if (status !== "valid") return UNAVAILABLE;
  const certificate = toSummary((answer as { certificate?: unknown }).certificate);
  return certificate ? { status: "valid", certificate } : UNAVAILABLE;
}

function toSummary(value: unknown): CertificateSummary | null {
  if (typeof value !== "object" || value === null) return null;
  const { candidateName, track, issuedAt, technicalScore, reasoningScore, independenceScore } = value as Record<
    keyof CertificateSummary,
    unknown
  >;
  if (typeof candidateName !== "string" || candidateName.trim() === "") return null;
  if (!isCertificateTrack(track) || !isIssuedAt(issuedAt)) return null;
  if (![technicalScore, reasoningScore, independenceScore].every(isCertificateScore)) return null;
  return {
    candidateName,
    track,
    issuedAt,
    technicalScore: technicalScore as number,
    reasoningScore: reasoningScore as number,
    independenceScore: independenceScore as number,
  };
}
