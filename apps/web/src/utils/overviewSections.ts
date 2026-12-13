import type { AssessmentOverview } from "@/schemas/assessmentOverview";
import type { CertificatePage } from "@/schemas/certificateList";
import type {
  DashboardCertificateList,
  DashboardOverview,
  DashboardSection,
  TrackAvailability,
} from "@/schemas/dashboard";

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

/** What the dashboard needs from the certificate list's infinite query. */
export type CertificatesQuery = {
  data: { pages: CertificatePage[] } | undefined;
  isError: boolean;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  fetchNextPage: () => unknown;
  refetch: () => unknown;
};

/**
 * The certificate pages loaded so far as the dashboard's section. `more` is null only when FastAPI says there
 * is no next page: the history says a pass has no certificate only then. A failed first read is failed with
 * a retry, never an empty list.
 */
export function certificatesSection(query: CertificatesQuery): DashboardSection<DashboardCertificateList> {
  if (query.data) {
    const items = query.data.pages.flatMap((page) => page.items);
    const more = query.hasNextPage
      ? { pending: query.isFetchingNextPage, load: () => void query.fetchNextPage() }
      : null;
    return { status: "ready", data: { items, more } };
  }
  if (query.isError) return { status: "failed", retry: () => void query.refetch() };
  return { status: "loading" };
}
