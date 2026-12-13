"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";

import { useTRPC, useTRPCClient } from "@/trpc/client";
import { feedbackState, needsFeedback, needsReport, reportState } from "@/utils/assessmentResults";

const STEP = { staleTime: Number.POSITIVE_INFINITY, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false };

/**
 * The results page's data: the candidate's own assessment as FastAPI stored it, plus the two steps it may
 * still have to produce, the report and then the feedback (BR-006, BR-007, BR-015).
 *
 * Each step is asked for once, when the stored state says it is due, through a query whose function sends
 * the step's mutation: one request per page view (React's double mount and window focus send no second
 * one), no effect. FastAPI stores each step once and returns it as stored afterwards, so asking again is
 * safe; `retry` asks again after a pending or failed step. After a step, the assessment is read again:
 * FastAPI may decide the pass when the report is produced (D-03).
 */
export function useAssessmentResults(sessionId: string) {
  const trpc = useTRPC();
  const client = useTRPCClient();
  const queryClient = useQueryClient();
  const resultsOptions = trpc.assessment.getResults.queryOptions({ sessionId });
  const results = useQuery(resultsOptions);
  const data = results.data;

  const refreshResults = () => queryClient.invalidateQueries({ queryKey: resultsOptions.queryKey });

  const reportRequest = useQuery({
    ...STEP,
    queryKey: ["assessmentResults", "report", sessionId],
    queryFn: async () => {
      const outcome = await client.assessment.requestReport.mutate({ sessionId });
      await refreshResults();
      return outcome;
    },
    enabled: data !== undefined && needsReport(data),
  });
  const report = data === undefined ? null : reportState(data, reportRequest);
  const reportValue = report?.kind === "ready" ? report.value : null;

  const feedbackRequest = useQuery({
    ...STEP,
    queryKey: ["assessmentResults", "feedback", sessionId],
    queryFn: async () => {
      const outcome = await client.assessment.requestFeedback.mutate({ sessionId });
      await refreshResults();
      return outcome;
    },
    enabled: data !== undefined && needsFeedback(data, reportValue),
  });
  const feedback = data === undefined ? null : feedbackState(data, reportValue, feedbackRequest);

  // Read fresh, never from the dashboard's cache: this assessment's end is what starts the waits (BR-014).
  const overview = useQuery({
    ...trpc.assessment.getOverview.queryOptions(),
    staleTime: 0,
    enabled: data?.status === "not_passed" || data?.status === "abandoned",
  });

  return {
    results,
    tracks: overview.data?.tracks ?? [],
    report,
    feedback,
    retryReport: () => void reportRequest.refetch(),
    retryFeedback: () => void feedbackRequest.refetch(),
    reload: () => void refreshResults(),
  };
}
