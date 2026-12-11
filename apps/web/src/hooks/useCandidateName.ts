"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The logged-in candidate's own name, or null. FastAPI decides; this only caches its answer. */
export function useCandidateName() {
  const trpc = useTRPC();
  return useQuery(trpc.account.getCandidateName.queryOptions());
}
