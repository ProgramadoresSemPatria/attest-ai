"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";
import { replaceSession } from "@/utils/sessionCache";

/** This session goes on with new cookies; FastAPI ended the others (BR-022). */
export function useChangePassword() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.changePassword.mutationOptions({
      onSuccess: (account) => replaceSession(queryClient, trpc.auth.getSession.queryKey(), account),
    }),
  );
}
