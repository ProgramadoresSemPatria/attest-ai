import { z } from "zod";

import { AssessmentStatusSchema, TrackSchema } from "@/schemas/assessment";
import { IssuedAtSchema } from "@/schemas/certificateVerification";

/**
 * The dashboard's view of the logged-in candidate's own assessments, tracks and certificates. These are the
 * shapes the screen renders, not a FastAPI contract: the BFF procedures map FastAPI's answers into them.
 * Statuses are main's eight (`AssessmentStatusSchema`) and every date and availability comes from the
 * server: nothing here decides a rule. Until a route serves a section, the dashboard shows it unavailable.
 */

const ServerTimeSchema = z.iso.datetime({ offset: true });

/**
 * The statuses of the listed assessment not finished yet (BR-014): it blocks a new start until it ends. One
 * being generated is never listed; the tracks show it as in progress.
 */
export const OpenStatusSchema = AssessmentStatusSchema.extract([
  "in_progress",
  "submitted",
  "interviewing",
  "pending",
]);

export const DashboardCurrentAssessmentSchema = z.object({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: OpenStatusSchema,
  startedAt: ServerTimeSchema,
  /** When the challenge time ends, set by the server; null until the challenge is ready. */
  deadline: ServerTimeSchema.nullable(),
});

/** How a finished assessment ended, as FastAPI stored it. */
export const DashboardEndedStatusSchema = AssessmentStatusSchema.extract(["passed", "not_passed", "abandoned"]);

export const DashboardHistoryEntrySchema = z.object({
  assessmentId: z.uuid(),
  track: TrackSchema,
  status: DashboardEndedStatusSchema,
  startedAt: ServerTimeSchema,
  endedAt: ServerTimeSchema,
  hasReport: z.boolean(),
});

/**
 * Whether the logged-in candidate can start a track now, as the server's start rule says (BR-001, BR-014,
 * D-11, `CODE_TRACKS_OPEN`): open; unavailable (its code cannot run yet); blocked by the assessment in
 * progress; or waiting until `opensAt`.
 */
export const TrackAvailabilitySchema = z.discriminatedUnion("availability", [
  z.object({ track: TrackSchema, availability: z.literal("open") }),
  z.object({ track: TrackSchema, availability: z.literal("unavailable") }),
  z.object({ track: TrackSchema, availability: z.literal("in_progress") }),
  z.object({ track: TrackSchema, availability: z.literal("waiting"), opensAt: ServerTimeSchema }),
]);

/** The candidate's assessments: at most one in progress (BR-014) and the finished ones, newest first. */
export const DashboardOverviewSchema = z.object({
  current: DashboardCurrentAssessmentSchema.nullable(),
  history: z.array(DashboardHistoryEntrySchema),
});

const CertificateHashSchema = z.string().regex(/^[0-9a-f]{64}$/);

/**
 * One certificate issued to the candidate, as Agent 1's `GET /api/v1/account/certificates` reports it. Its
 * integrity is the server's recompute check (the same as public verification): a valid one carries its
 * track and issue time; an invalid one carries neither, since its stored record is not trusted.
 */
export const DashboardCertificateSchema = z.discriminatedUnion("integrity", [
  z.object({
    integrity: z.literal("valid"),
    certificateHash: CertificateHashSchema,
    assessmentId: z.uuid(),
    track: TrackSchema,
    // UTC in whole seconds, as the certificate records it: the same rule `formatIssueDate` enforces.
    issuedAt: IssuedAtSchema,
  }),
  z.object({
    integrity: z.literal("invalid"),
    certificateHash: CertificateHashSchema,
    assessmentId: z.uuid(),
  }),
]);

export type OpenStatus = z.infer<typeof OpenStatusSchema>;
export type TrackAvailability = z.infer<typeof TrackAvailabilitySchema>;
export type DashboardCurrentAssessment = z.infer<typeof DashboardCurrentAssessmentSchema>;
export type DashboardEndedStatus = z.infer<typeof DashboardEndedStatusSchema>;
export type DashboardHistoryEntry = z.infer<typeof DashboardHistoryEntrySchema>;
export type DashboardOverview = z.infer<typeof DashboardOverviewSchema>;
export type DashboardCertificate = z.infer<typeof DashboardCertificateSchema>;

/**
 * The certificates loaded so far, newest first. The route is paginated: `more` loads the next page and is
 * null on the last one, so a long list is never cut off without saying so.
 */
export type DashboardCertificateList = {
  items: DashboardCertificate[];
  more: { pending: boolean; load: () => void } | null;
};

/**
 * One dashboard section's data. `unavailable`: there is no source for it yet (no FastAPI route), so the
 * screen says so instead of showing an empty list; `failed`: the source answered an error.
 */
export type DashboardSection<T> =
  | { status: "loading" }
  | { status: "unavailable" }
  | { status: "failed"; retry: () => void }
  | { status: "ready"; data: T };
