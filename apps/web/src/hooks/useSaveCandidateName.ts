"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Saves the name as typed; a saved one replaces the cached name. A refused one changes nothing. */
export function useSaveCandidateName() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.account.saveCandidateName.mutationOptions({
      onSuccess: (result) => {
        if (result.status === "saved") {
          queryClient.setQueryData(trpc.account.getCandidateName.queryKey(), { name: result.name });
        }
      },
    }),
  );
}
