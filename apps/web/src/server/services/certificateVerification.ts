import { ERROR_CODES } from "@/constants/errorCodes";
import {
  type CertificateVerificationResult,
  CertificateVerificationResponseSchema,
} from "@/schemas/certificateVerification";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError } from "@/server/utils/fastapi/errors";

export type { CertificateSummary, CertificateVerificationResult } from "@/schemas/certificateVerification";

/** SHA-256 as 64 lowercase hex characters (ADR 0004). Taken as sent: never trimmed or lower-cased. */
const CERTIFICATE_ID = /^[0-9a-f]{64}$/;

/**
 * Asks FastAPI whether a certificate is valid, for the public verification page (BR-009).
 *
 * - Anonymous: the call carries no cookie, authorization or other header of the visitor, only `accept`.
 * - Never stored (ADR 0005, 2026-12-10 amendment): `fetch` runs with `cache: "no-store"`, nothing goes
 *   through the Redis public read cache or Next's cache, and nothing is memoized between calls.
 * - A malformed identifier answers `not_found` without a request, as the API would.
 * - Fails closed: only a 200 that passes the strict schema is `valid` or `invalid`, only FastAPI's own
 *   404 `NOT_FOUND` is `not_found`; anything else, a timeout included, is `unavailable`.
 * - Logs never hold the identifier, not even a prefix, nor an upstream message.
 */
export async function verifyCertificate(certificateId: string): Promise<CertificateVerificationResult> {
  if (typeof certificateId !== "string" || !CERTIFICATE_ID.test(certificateId)) {
    return { status: "not_found" };
  }

  try {
    const answer = await callApi(
      { forwardHeaders: new Headers(), setCookies: [] },
      {
        method: "GET",
        path: `${API_PREFIX}/certificate/${certificateId}`,
        schema: CertificateVerificationResponseSchema,
      },
    );
    if (answer.status === "valid") return { status: "valid", certificate: answer.certificate };
    return { status: "invalid" };
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && error.code === ERROR_CODES.NOT_FOUND) {
      return { status: "not_found" };
    }
    console.error(`Certificate verification unavailable: ${describe(error)}.`);
    return { status: "unavailable" };
  }
}

const KNOWN_CODES: ReadonlySet<string> = new Set(Object.values(ERROR_CODES));

/**
 * Status and code of a FastAPI failure, or only the error's type: never a message, a URL or the id. A code
 * outside the catalogue is not echoed, so an upstream body cannot write into the log.
 */
function describe(error: unknown): string {
  if (error instanceof ApiError) {
    return `${error.status} ${KNOWN_CODES.has(error.code) ? error.code : "unknown code"}`;
  }
  return error instanceof Error ? error.name : typeof error;
}
