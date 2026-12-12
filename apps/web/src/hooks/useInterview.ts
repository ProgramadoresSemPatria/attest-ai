"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The interview's current question, or its end. The server decides both. */
export function useInterview(sessionId: string) {
  const trpc = useTRPC();
  return useQuery(trpc.assessment.getInterview.queryOptions({ sessionId }));
}