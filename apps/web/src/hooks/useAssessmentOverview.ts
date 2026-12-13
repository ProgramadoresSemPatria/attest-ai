"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";
import { isPreparing } from "@/utils/assessmentOverview";

/** How often to read again while a challenge is being prepared. */
const PREPARING_REFETCH_MS = 3_000;

/** The candidate's own assessments and each track's availability, for the dashboard. */
export function useAssessmentOverview() {
  const trpc = useTRPC();
  return useQuery({
    ...trpc.assessment.getOverview.queryOptions(),
    refetchInterval: (query) => (isPreparing(query.state.data) ? PREPARING_REFETCH_MS : false),
  });
}
