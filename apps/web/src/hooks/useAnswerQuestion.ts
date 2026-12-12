"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** The answer comes back with the next question, or the end: it becomes the interview without a refetch. */
export function useAnswerQuestion() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.assessment.answerQuestion.mutationOptions({
      onSuccess: (interview, { sessionId }) =>
        queryClient.setQueryData(trpc.assessment.getInterview.queryKey({ sessionId }), interview),
    }),
  );
}