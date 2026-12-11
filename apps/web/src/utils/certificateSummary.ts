import {
  type CertificateSummary,
  CertificateSummarySchema,
  type CertificateVerificationResult,
  IssuedAtSchema,
  type Track,
} from "@/schemas/certificateVerification";

/**
 * Display helpers for a certificate's public summary (BR-009). The contract (fields, tracks, score and
 * timestamp rules) is the BFF's, in `@/schemas/certificateVerification`: nothing here redefines it.
 */

/** Track names stay in English on every screen (docs/frontend-plan.md glossary). */
export const TRACK_LABELS = {
  data_engineer: "Data Engineer",
  ai_engineer: "AI Engineer",
  full_stack_engineer: "Full Stack Engineer",
} as const satisfies Record<Track, string>;

export const SCORE_MAX = 100;

/** The three scores, in the order every screen shows them, with their pt-BR labels. */
export const SCORE_LABELS = [
  { key: "technicalScore", label: "Competência técnica" },
  { key: "reasoningScore", label: "Raciocínio" },
  { key: "independenceScore", label: "Independence Score" },
] as const satisfies ReadonlyArray<{ key: keyof CertificateSummary; label: string }>;

const UNAVAILABLE = { status: "unavailable" } as const satisfies CertificateVerificationResult;

const ISSUE_DATE = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  // The date in UTC, the time zone the certificate records: the same on every server and every reader.
  timeZone: "UTC",
});

/** `2026-12-08T14:03:07Z` → `08/12/2026`. Throws on a value the BFF's `IssuedAtSchema` refuses. */
export function formatIssueDate(issuedAt: string): string {
  if (!IssuedAtSchema.safeParse(issuedAt).success) throw new Error("issuedAt must be a UTC timestamp.");
  return ISSUE_DATE.format(new Date(issuedAt));
}

/**
 * The page's own fail-closed allowlist, applied to whatever `verify` answers (the BFF already validated it;
 * this guards the page against a wrong `verify` or a future change). Keeps the status, and for a valid
 * certificate only the six BR-009 fields, picked one by one and checked with the BFF's schema. A name of
 * only spaces is refused too: the page would show an empty name. Anything else is "unavailable".
 */
export function toViewResult(answer: unknown): CertificateVerificationResult {
  if (typeof answer !== "object" || answer === null) return UNAVAILABLE;
  const { status } = answer as { status?: unknown };
  if (status === "invalid" || status === "not_found" || status === "unavailable") return { status };
  if (status !== "valid") return UNAVAILABLE;
  const certificate = toCertificateSummary((answer as { certificate?: unknown }).certificate);
  return certificate ? { status: "valid", certificate } : UNAVAILABLE;
}

/**
 * Only the six BR-009 fields of `value`, picked one by one and checked with the BFF's schema, or null when
 * any is missing or out of contract (a score outside 0 to 100, a name of only spaces). Whatever else the
 * object carries (salt, assessment id, feedback) is never read.
 */
export function toCertificateSummary(value: unknown): CertificateSummary | null {
  if (typeof value !== "object" || value === null) return null;
  const { candidateName, track, issuedAt, technicalScore, reasoningScore, independenceScore } = value as Record<
    keyof CertificateSummary,
    unknown
  >;
  const parsed = CertificateSummarySchema.safeParse({
    candidateName,
    track,
    issuedAt,
    technicalScore,
    reasoningScore,
    independenceScore,
  });
  if (!parsed.success || parsed.data.candidateName.trim() === "") return null;
  return parsed.data;
}
