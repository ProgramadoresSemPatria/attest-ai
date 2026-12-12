import "server-only";

import { parsePublicOrigin } from "@/utils/certificateVerification";

/**
 * The origin recruiters reach this app on, from `PUBLIC_ORIGIN`. Read at call time, never from the
 * request: a forged `Host` header must not change where a certificate's link or QR Code points.
 * Null when unset or refused by `parsePublicOrigin`.
 */
export function publicOrigin(): string | null {
  return parsePublicOrigin(process.env.PUBLIC_ORIGIN);
}
