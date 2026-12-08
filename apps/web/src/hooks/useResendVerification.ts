"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

export function useResendVerification() {
  return useMutation(useTRPC().auth.resendVerification.mutationOptions());
}
