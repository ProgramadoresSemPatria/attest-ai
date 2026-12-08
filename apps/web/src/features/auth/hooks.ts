"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTRPC } from "@/services/trpc/client";
import type { Account } from "./schemas";

/** The logged-in account, or null. FastAPI decides; this only caches its answer. */
export function useSession() {
  const trpc = useTRPC();
  return useQuery(trpc.auth.session.queryOptions(undefined, { staleTime: 5 * 60 * 1000 }));
}

/** Login and e-mail verification both open a session: store the account without a refetch. */
function useOpenSession() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return (account: Account) =>
    queryClient.setQueryData(trpc.auth.session.queryKey(), account);
}

export function useLogin() {
  const trpc = useTRPC();
  const openSession = useOpenSession();
  return useMutation(trpc.auth.login.mutationOptions({ onSuccess: openSession }));
}

export function useVerifyEmail() {
  const trpc = useTRPC();
  const openSession = useOpenSession();
  return useMutation(trpc.auth.verifyEmail.mutationOptions({ onSuccess: openSession }));
}

/** Logout and a password reset end the session: drop everything cached for that account. */
export function useLogout() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.logout.mutationOptions({
      onSettled: () => {
        queryClient.clear();
        queryClient.setQueryData(trpc.auth.session.queryKey(), null);
      },
    }),
  );
}

export function useResetPassword() {
  const trpc = useTRPC();
  const queryClient = useQueryClient();
  return useMutation(
    trpc.auth.resetPassword.mutationOptions({
      onSuccess: () => {
        queryClient.clear();
        queryClient.setQueryData(trpc.auth.session.queryKey(), null);
      },
    }),
  );
}

export function useSignUp() {
  return useMutation(useTRPC().auth.signUp.mutationOptions());
}

export function useResendVerification() {
  return useMutation(useTRPC().auth.resendVerification.mutationOptions());
}

export function useForgotPassword() {
  return useMutation(useTRPC().auth.forgotPassword.mutationOptions());
}
