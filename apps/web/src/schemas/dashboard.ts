import { z } from "zod";

import { AssessmentStatusSchema, TrackSchema } from "@/schemas/assessment";
import { ListedCertificateSchema } from "@/schemas/certificateList";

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

/**
 * The waits BR-014 applies after an assessment ends, in days, as the server is configured (0 is no wait):
 * `sameTrack` whatever the outcome, `otherTracks` only after not passing, abandoning included.
 */
export const WaitDaysSchema = z.object({ sameTrack: z.int().min(0), otherTracks: z.int().min(0) });

/** The candidate's assessments: at most one in progress (BR-014) and the finished ones, newest first. */
export const DashboardOverviewSchema = z.object({
  current: DashboardCurrentAssessmentSchema.nullable(),
  history: z.array(DashboardHistoryEntrySchema),
  waitDays: WaitDaysSchema,
});

/**
 * One certificate issued to the candidate: the item `certificate.listMine` serves, as FastAPI's
 * `GET /api/v1/account/certificates` answers it. Its integrity is the server's recompute check (the same as
 * public verification): a valid one carries its track and issue time; an invalid one carries neither.
 */
export const DashboardCertificateSchema = ListedCertificateSchema;

export type OpenStatus = z.infer<typeof OpenStatusSchema>;
export type TrackAvailability = z.infer<typeof TrackAvailabilitySchema>;
export type DashboardCurrentAssessment = z.infer<typeof DashboardCurrentAssessmentSchema>;
export type DashboardEndedStatus = z.infer<typeof DashboardEndedStatusSchema>;
export type DashboardHistoryEntry = z.infer<typeof DashboardHistoryEntrySchema>;
export type WaitDays = z.infer<typeof WaitDaysSchema>;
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
