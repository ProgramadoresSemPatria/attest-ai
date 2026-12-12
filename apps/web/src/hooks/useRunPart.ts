"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Runs one part on its visible data or tests, without submitting (BR-019). Each part keeps its own run. */
export function useRunPart() {
  const trpc = useTRPC();
  return useMutation(trpc.assessment.runPart.mutationOptions());
}
