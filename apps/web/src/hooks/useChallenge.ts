"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The assessment's challenge: scenario and parts, or where the assessment went next. The server decides. */
export function useChallenge(sessionId: string) {
  const trpc = useTRPC();
  return useQuery(trpc.assessment.getChallenge.queryOptions({ sessionId }));
}
