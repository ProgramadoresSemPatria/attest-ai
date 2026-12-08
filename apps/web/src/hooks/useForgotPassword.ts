"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

export function useForgotPassword() {
  return useMutation(useTRPC().auth.forgotPassword.mutationOptions());
}
