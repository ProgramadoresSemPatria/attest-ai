"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";
import { replaceSession } from "@/utils/sessionCache";

/** Login answers with the account: it becomes the session without a refetch. */
export function useLogin() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.login.mutationOptions({
      onSuccess: (account) => replaceSession(queryClient, trpc.auth.getSession.queryKey(), account),
    }),
  );
}
