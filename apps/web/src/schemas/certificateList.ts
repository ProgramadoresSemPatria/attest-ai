import { z } from "zod";

import { IssuedAtSchema, TrackSchema } from "@/schemas/certificateVerification";
import { isCertificateId } from "@/utils/certificateVerification";

// FastAPI `GET /api/v1/account/certificates` (ADR 0004, BR-008): the logged-in candidate's own certificates,
// a page at a time. FastAPI scopes the list to the session's account and decides each certificate's
// integrity with the same recompute as public verification; nothing here derives either.

/** Bounds of a page, as FastAPI accepts them (out of range answers 422). */
export const CERTIFICATE_PAGE_MAX = 50;

/** FastAPI refuses a longer cursor with 422; its own are 64 hex characters, but the contract keeps them opaque. */
export const CURSOR_MAX = 256;

/**
 * One page request. `cursor` is FastAPI's `nextCursor`, passed back as it came: opaque, never built here.
 * The name matches tRPC's infinite query input, so `useInfiniteQuery` can page through it.
 */
export const CertificateListInputSchema = z.object({
  limit: z.int().min(1).max(CERTIFICATE_PAGE_MAX).optional(),
  cursor: z.string().min(1).max(CURSOR_MAX).nullish(),
});

const CertificateHashSchema = z.string().refine(isCertificateId);

/** A certificate whose stored record recomputes to its hash: its track and issue time can be shown. */
export const ValidListedCertificateSchema = z.strictObject({
  integrity: z.literal("valid"),
  certificateHash: CertificateHashSchema,
  assessmentId: z.uuid(),
  track: TrackSchema,
  issuedAt: IssuedAtSchema,
});

/** A certificate whose record does not recompute: none of its fields are trusted, so none are served. */
export const InvalidListedCertificateSchema = z.strictObject({
  integrity: z.literal("invalid"),
  certificateHash: CertificateHashSchema,
  assessmentId: z.uuid(),
});

/**
 * Strict on every level: an answer carrying anything else (a salt, a record format, a candidate's name or
 * scores) is outside the contract and refused as a bad response, never passed to the browser.
 */
export const ListedCertificateSchema = z.discriminatedUnion("integrity", [
  ValidListedCertificateSchema,
  InvalidListedCertificateSchema,
]);

export const CertificatePageSchema = z.strictObject({
  items: z.array(ListedCertificateSchema).max(CERTIFICATE_PAGE_MAX),
  nextCursor: z.string().min(1).nullable(),
});

export type CertificateListInput = z.infer<typeof CertificateListInputSchema>;
export type ValidListedCertificate = z.infer<typeof ValidListedCertificateSchema>;
export type InvalidListedCertificate = z.infer<typeof InvalidListedCertificateSchema>;
export type ListedCertificate = z.infer<typeof ListedCertificateSchema>;
export type CertificatePage = z.infer<typeof CertificatePageSchema>;
