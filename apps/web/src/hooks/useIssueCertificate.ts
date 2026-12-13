"use client";

import { useMutation } from "@tanstack/react-query";

import { useTRPC } from "@/trpc/client";

/**
 * Requests the logged-in candidate's certificate for one assessment. `data` is FastAPI's decision
 * (`CertificateIssueOutcome`); `error` is an operational failure (session, outage, timeout, bad answer),
 * shown with `getErrorMessage`, never as a refusal. Asking again for the same assessment is safe: FastAPI
 * returns the same certificate (`existing`).
 */
export function useIssueCertificate() {
  const trpc = useTRPC();
  return useMutation(trpc.certificate.issueCertificate.mutationOptions());
}
