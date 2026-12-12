"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/**
 * Drops everything cached for the account even when the call fails: never show stale data.
 * The session query is kept and set to null, not removed: every component watching it (the page, not
 * only the menu that called this) then sees the logout: the dashboard gives way to the landing.
 */
export function useLogout() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.logout.mutationOptions({
      onSettled: () => {
        const sessionKey = trpc.auth.getSession.queryKey();
        const session = queryClient.getQueryCache().find({ queryKey: sessionKey, exact: true });
        queryClient.removeQueries({ predicate: (query) => query !== session });
        queryClient.setQueryData(sessionKey, null);
      },
    }),
  );
}
