import { TRACK_DOCUMENTATION } from "./tracks";

/** Where `@monaco-editor/react` loads the editor from (TD-02): this path only, not the whole CDN. */
const MONACO = "https://cdn.jsdelivr.net/npm/monaco-editor@0.55.1/";

/** The documentation sites shown inside the challenge, the only ones the app may frame (BR-005, D-13). */
const DOCUMENTATION = [...new Set(Object.values(TRACK_DOCUMENTATION).map(({ url }) => new URL(url).origin))];

/**
 * The Content-Security-Policy, the same for every page. Scripts keep `'unsafe-inline'`: a per-request nonce
 * cannot reach the prerendered shells of `cacheComponents`, so an injected inline script is not stopped here,
 * only by React's escaping. What it does stop: framing this site, and scripts, connections, forms and frames
 * to any origin not listed. `next dev` also needs `eval`.
 */
export function contentSecurityPolicy(dev: boolean): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'unsafe-inline' ${MONACO}${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' 'unsafe-inline' ${MONACO}`,
    `font-src 'self' data: ${MONACO}`,
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    // Monaco starts its language workers from blobs that import the script above.
    "worker-src 'self' blob:",
    `frame-src ${DOCUMENTATION.join(" ")}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

/**
 * Sent with every answer of the web (`next.config.ts`). No Referrer-Policy: the browsers' default is already
 * `strict-origin-when-cross-origin`, and one set here would replace the `no-referrer` FastAPI puts on the
 * Google and GitHub callback, whose URL carries their code (BR-016).
 */
export function securityHeaders(dev: boolean): Array<{ key: string; value: string }> {
  return [
    { key: "Content-Security-Policy", value: contentSecurityPolicy(dev) },
    { key: "X-Frame-Options", value: "DENY" },
    { key: "X-Content-Type-Options", value: "nosniff" },
    // Browsers ignore it over plain HTTP, so local runs are unaffected.
    { key: "Strict-Transport-Security", value: "max-age=31536000" },
    // The assessment uses the camera (video only) and fullscreen on this site alone (BR-021).
    { key: "Permissions-Policy", value: "camera=(self), fullscreen=(self), microphone=(), geolocation=(), payment=(), usb=()" },
  ];
}
