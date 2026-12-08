import { z } from "zod";

import { ERROR_CODES } from "@/constants/errorCodes";

/** A FastAPI answer that was not a success, or FastAPI not answering at all. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** FastAPI's error shape: `{ "error": { "code", "message" } }`. */
export const ApiErrorBodySchema = z.object({
  error: z.object({ code: z.string(), message: z.string() }),
});
export type ApiErrorBody = z.infer<typeof ApiErrorBodySchema>;

export function apiErrorFrom(status: number, body: unknown): ApiError {
  const parsed = ApiErrorBodySchema.safeParse(body);
  if (parsed.success) {
    return new ApiError(status, parsed.data.error.code, parsed.data.error.message);
  }
  return new ApiError(status, ERROR_CODES.UPSTREAM_ERROR, "Something went wrong, try again shortly.");
}

export const UNAVAILABLE = (): ApiError =>
  new ApiError(503, ERROR_CODES.SERVICE_UNAVAILABLE, "Service temporarily unavailable, try again shortly.");

export const TIMED_OUT = (): ApiError =>
  new ApiError(504, ERROR_CODES.UPSTREAM_TIMEOUT, "The service took too long to answer, try again shortly.");

export const BAD_RESPONSE = (): ApiError =>
  new ApiError(502, ERROR_CODES.BAD_UPSTREAM_RESPONSE, "Something went wrong, try again shortly.");

export function isTimeout(error: unknown): boolean {
  return error instanceof DOMException && error.name === "TimeoutError";
}
