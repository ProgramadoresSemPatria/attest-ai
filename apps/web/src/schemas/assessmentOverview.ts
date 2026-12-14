import { z } from "zod";

import { AssessmentStatusSchema, TrackSchema } from "@/schemas/assessment";
import { DashboardOverviewSchema, TrackAvailabilitySchema } from "@/schemas/dashboard";

// FastAPI's `GET /api/v1/assessment` (`AccountAssessmentsOut` in `docs/assessment-api.md`), snake_case, parsed
// strictly: a summary or availability outside the contract is a bad response, never dropped or guessed.

const Timestamp = z.iso.datetime({ offset: true });

const SummaryAnswerSchema = z.strictObject({
  id: z.uuid(),
  track: TrackSchema,
  status: AssessmentStatusSchema,
  started_at: Timestamp,
  deadline: Timestamp.nullable(),
  ended_at: Timestamp.nullable(),
  has_report: z.boolean(),
});

const TrackAnswerSchema = z.strictObject({
  track: TrackSchema,
  availability: z.enum(["open", "unavailable", "in_progress", "waiting"]),
  opens_at: Timestamp.nullable(),
  assessment_id: z.uuid().nullable(),
});

export const AccountAssessmentsAnswerSchema = z.strictObject({
  current: SummaryAnswerSchema.nullable(),
  history: z.array(SummaryAnswerSchema),
  tracks: z.array(TrackAnswerSchema),
  wait_days: z.strictObject({ same_track: z.int().min(0), other_tracks: z.int().min(0) }),
});

/** What the dashboard reads: its overview (`dashboard.ts`) and each track's availability. */
export const AssessmentOverviewSchema = DashboardOverviewSchema.extend({ tracks: z.array(TrackAvailabilitySchema) });

export type AccountAssessmentsAnswer = z.infer<typeof AccountAssessmentsAnswerSchema>;
export type AssessmentOverview = z.infer<typeof AssessmentOverviewSchema>;
