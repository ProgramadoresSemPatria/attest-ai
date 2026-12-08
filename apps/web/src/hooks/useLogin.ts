"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Login answers with the account: it becomes the session without a refetch. */
export function useLogin() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.login.mutationOptions({
      onSuccess: (account) => queryClient.setQueryData(trpc.auth.getSession.queryKey(), account),
    }),
  );
}
