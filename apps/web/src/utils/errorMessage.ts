import {
  ERROR_MESSAGES,
  type ErrorCode,
  GENERIC_ERROR_MESSAGE,
  TRPC_ERROR_MESSAGES,
} from "@/constants/errorCodes";

type ErrorData = { apiCode?: unknown; code?: unknown };

function errorData(error: unknown): ErrorData | null {
  if (typeof error !== "object" || error === null || !("data" in error)) return null;
  const { data } = error;
  return typeof data === "object" && data !== null ? (data as ErrorData) : null;
}

/** FastAPI's error code, set by the BFF's errorFormatter; null when the error never reached it. */
function apiCode(error: unknown): string | null {
  const code = errorData(error)?.apiCode;
  return typeof code === "string" ? code : null;
}

function isKnownCode(code: string): code is ErrorCode {
  return Object.hasOwn(ERROR_MESSAGES, code);
}

/** A pt-BR message a person can act on: by FastAPI's code, then by tRPC's code, then generic. */
export function getErrorMessage(error: unknown): string {
  const fromApi = apiCode(error);
  if (fromApi !== null && isKnownCode(fromApi)) return ERROR_MESSAGES[fromApi];
  const trpcCode = errorData(error)?.code;
  if (typeof trpcCode === "string" && Object.hasOwn(TRPC_ERROR_MESSAGES, trpcCode)) {
    return TRPC_ERROR_MESSAGES[trpcCode as keyof typeof TRPC_ERROR_MESSAGES] ?? GENERIC_ERROR_MESSAGE;
  }
  return GENERIC_ERROR_MESSAGE;
}

export function hasErrorCode(error: unknown, code: ErrorCode): boolean {
  return apiCode(error) === code;
}
