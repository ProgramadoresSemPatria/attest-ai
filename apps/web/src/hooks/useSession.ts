"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The logged-in account, or null. FastAPI decides; this only caches its answer. */
export function useSession() {
  const trpc = useTRPC();
  return useQuery(trpc.auth.getSession.queryOptions(undefined, { staleTime: 5 * 60 * 1000 }));
}
