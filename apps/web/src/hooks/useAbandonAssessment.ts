"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/**
 * Abandons the candidate's assessment. FastAPI decides; an assessment already ended answers a conflict.
 * Either way the overview is read again, so the dashboard shows what FastAPI stored.
 */
export function useAbandonAssessment() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.assessment.abandonAssessment.mutationOptions({
      onSettled: () => queryClient.invalidateQueries({ queryKey: trpc.assessment.getOverview.queryKey() }),
    }),
  );
}
