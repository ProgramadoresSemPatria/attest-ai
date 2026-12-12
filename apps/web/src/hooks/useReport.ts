"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** How often to ask again while the report is being graded. */
const GRADING_POLL_MS = 3_000;

/** The assessment's report. While the server is still grading, it asks again on its own. */
export function useReport(sessionId: string) {
  const trpc = useTRPC();
  return useQuery(
    trpc.assessment.getReport.queryOptions(
      { sessionId },
      { refetchInterval: (query) => (query.state.data?.status === "generating" ? GRADING_POLL_MS : false) },
    ),
  );
}
