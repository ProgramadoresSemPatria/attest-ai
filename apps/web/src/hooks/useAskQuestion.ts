"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Asks again for a question the AI failed to write: the answer becomes the interview without a refetch. */
export function useAskQuestion() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.assessment.askQuestion.mutationOptions({
      onSuccess: (interview, { sessionId }) =>
        queryClient.setQueryData(trpc.assessment.getInterview.queryKey({ sessionId }), interview),
    }),
  );
}
