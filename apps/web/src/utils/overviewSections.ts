import type { AssessmentOverview } from "@/schemas/assessmentOverview";
import type { DashboardOverview, DashboardSection, TrackAvailability } from "@/schemas/dashboard";

/** What the dashboard needs from the overview query: its data, whether it failed, and how to read again. */
export type OverviewQuery = {
  data: AssessmentOverview | undefined;
  isError: boolean;
  refetch: () => unknown;
};

/**
 * The overview query as the dashboard's two sections. A failed read is shown as failed with a retry, never as
 * an empty history or as every track closed.
 */
export function overviewSections(query: OverviewQuery): {
  assessments: DashboardSection<DashboardOverview>;
  tracks: DashboardSection<TrackAvailability[]>;
} {
  if (query.data) {
    const { tracks, ...assessments } = query.data;
    return { assessments: { status: "ready", data: assessments }, tracks: { status: "ready", data: tracks } };
  }
  if (query.isError) {
    const retry = () => void query.refetch();
    return { assessments: { status: "failed", retry }, tracks: { status: "failed", retry } };
  }
  return { assessments: { status: "loading" }, tracks: { status: "loading" } };
}
