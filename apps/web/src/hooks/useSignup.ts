"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

export function useSignup() {
  return useMutation(useTRPC().auth.signup.mutationOptions());
}
