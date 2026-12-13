"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The assessment's challenge: the scenario, its parts and the deadline. The server decides all of it. */
export function useChallenge(sessionId: string) {
  const trpc = useTRPC();
  return useQuery(trpc.assessment.getChallenge.queryOptions({ sessionId }));
}