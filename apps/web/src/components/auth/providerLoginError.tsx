"use client";

import { useSearchParams } from "next/navigation";

import { FormError } from "@/components/common/formError";
import { ERROR_MESSAGES, type ErrorCode, GENERIC_ERROR_MESSAGE } from "@/constants/errorCodes";

/**
 * The error a Google or GitHub login came back with: FastAPI's callback redirects to `/login?error=<code>`
 * (BR-016). An unknown code shows the generic message, never the raw value.
 */
export function ProviderLoginError() {
  const code = useSearchParams()?.get("error") ?? null;
  if (!code) return null;
  const message = Object.hasOwn(ERROR_MESSAGES, code)
    ? ERROR_MESSAGES[code as ErrorCode]
    : GENERIC_ERROR_MESSAGE;
  return <FormError message={message} />;
}
