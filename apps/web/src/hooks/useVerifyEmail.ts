"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";
import { replaceSession } from "@/utils/sessionCache";

/** A confirmed e-mail opens a session: the account becomes the session without a refetch. */
export function useVerifyEmail() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.verifyEmail.mutationOptions({
      onSuccess: (account) => replaceSession(queryClient, trpc.auth.getSession.queryKey(), account),
    }),
  );
}
