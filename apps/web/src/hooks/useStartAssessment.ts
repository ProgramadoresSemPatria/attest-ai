"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/** Starts an assessment. The server checks the track and creates it; the browser only opens what it answers. */
export function useStartAssessment() {
  const trpc = useTRPC();
  return useMutation(trpc.assessment.startAssessment.mutationOptions());
}
