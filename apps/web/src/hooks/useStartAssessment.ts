"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/**
 * Starts an assessment on a track: FastAPI generates and stores the challenge. An assessment already in
 * progress and a waiting period come back as outcomes; any other refusal is an error with FastAPI's code.
 */
export function useStartAssessment() {
  const trpc = useTRPC();
  return useMutation(trpc.assessment.startAssessment.mutationOptions());
}
