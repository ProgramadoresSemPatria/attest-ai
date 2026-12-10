"use client";

import { useQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The login providers that are on (BR-016). They change only with a deploy, so the answer is kept long. */
export function useProviders() {
  const trpc = useTRPC();
  return useQuery(trpc.auth.getProviders.queryOptions(undefined, { staleTime: 60 * 60 * 1000 }));
}
