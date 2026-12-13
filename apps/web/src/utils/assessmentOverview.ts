import type { AssessmentOverview } from "@/schemas/assessmentOverview";

/**
 * A challenge is being generated: FastAPI lists no current assessment yet, but a track is blocked by one in
 * progress. It becomes the current one within moments, so the dashboard reads again until it does.
 */
export function isPreparing(overview: AssessmentOverview | undefined): boolean {
  return overview !== undefined && overview.current === null && overview.tracks.some((t) => t.availability === "in_progress");
}
