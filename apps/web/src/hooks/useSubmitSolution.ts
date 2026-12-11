"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Sends the solution. The server runs it and decides what happens next; the browser only follows. */
export function useSubmitSolution() {
  const trpc = useTRPC();
  return useMutation(trpc.assessment.submitSolution.mutationOptions());
}
