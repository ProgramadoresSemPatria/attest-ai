import { ROUTES } from "@/constants/routes";

/**
 * A certificate id is its hash: SHA-256 written as exactly 64 lowercase hex characters (ADR 0004).
 * Anything else is refused as it is, never trimmed or lower-cased: a link must carry the stored id.
 */
const CERTIFICATE_ID = /^[0-9a-f]{64}$/;

/** Hosts where plain `http` is accepted, so a local run can build links; any other host needs `https`. */
const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

export function isCertificateId(value: unknown): value is string {
  return typeof value === "string" && CERTIFICATE_ID.test(value);
}

/**
 * The trusted public origin, from configuration only (never from a request's `Host` or `X-Forwarded-*`).
 * Accepts a bare origin such as `https://attest.example`, with at most one trailing slash; refuses a path,
 * query, fragment, credentials, a non-canonical spelling (upper case, default port) and `http` outside
 * loopback. Returns null when the value is missing or refused.
 */
export function parsePublicOrigin(raw: string | undefined): string | null {
  if (!raw) return null;
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  const secure = url.protocol === "https:";
  const loopback = url.protocol === "http:" && LOOPBACK_HOSTS.has(url.hostname);
  if (!secure && !loopback) return null;
  if (raw !== url.origin && raw !== `${url.origin}/`) return null;
  return url.origin;
}

/**
 * The absolute URL of a certificate's public verification page: the origin, the verify route and the id,
 * nothing else (no name, score, salt or assessment id). Throws on a malformed id or origin, so a QR Code
 * or link is never built for a page that does not exist.
 */
export function certificateVerificationUrl(origin: string, certificateId: string): string {
  if (!isCertificateId(certificateId)) {
    throw new Error("A certificate id must be 64 lowercase hex characters.");
  }
  if (parsePublicOrigin(origin) !== origin) {
    throw new Error("The public origin must be a bare https origin (http only on loopback).");
  }
  return `${origin}${ROUTES.VERIFY_CERTIFICATE}/${certificateId}`;
}
