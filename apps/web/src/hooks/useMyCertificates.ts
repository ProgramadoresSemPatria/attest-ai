"use client";

import { useInfiniteQuery } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The logged-in candidate's own certificates, newest first, a page at a time (`certificate.listMine`). */
export function useMyCertificates() {
  const trpc = useTRPC();
  return useInfiniteQuery(
    trpc.certificate.listMine.infiniteQueryOptions(
      {},
      { getNextPageParam: (page) => page.nextCursor ?? undefined },
    ),
  );
}
