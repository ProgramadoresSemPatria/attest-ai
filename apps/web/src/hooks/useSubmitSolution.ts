"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import type { SubmitOutcome, SubmitSolutionInput } from "@/schemas/assessment";
import { useTRPC, useTRPCClient } from "@/trpc/client";

/** How long to wait before sending again while another request runs the same solutions, and how often. */
const RUNNING_WAIT_MS = 1_500;
const RUNNING_RETRIES = 5;

/**
 * Sends the solutions. The server runs them and decides what happens next; the browser only follows.
 * While another request holds the step (a second tab, a retry), the same solutions are sent again after a
 * short wait: FastAPI returns what that request stored, and never runs them twice.
 */
export function useSubmitSolution() {
  const trpc = useTRPC();
  const client = useTRPCClient();
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: trpc.assessment.submitSolution.mutationKey(),
    mutationFn: async (input: SubmitSolutionInput): Promise<SubmitOutcome> => {
      for (let attempt = 0; ; attempt++) {
        const outcome = await client.assessment.submitSolution.mutate(input);
        if (outcome.status !== "running" || attempt >= RUNNING_RETRIES) return outcome;
        await new Promise((resolve) => setTimeout(resolve, RUNNING_WAIT_MS));
      }
    },
    onSuccess: (_outcome, { sessionId }) =>
      Promise.all([
        queryClient.invalidateQueries(trpc.assessment.getChallenge.queryFilter({ sessionId })),
        queryClient.invalidateQueries(trpc.assessment.getInterview.queryFilter({ sessionId })),
      ]),
  });
}
