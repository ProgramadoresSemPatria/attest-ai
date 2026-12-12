import type { CertificateSummary } from "@/schemas/certificateVerification";
import { publicOrigin } from "@/server/utils/publicOrigin";

import { CertificateDocumentView } from "./certificateDocumentView";

type CertificateDocumentProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored (`certificateHash` on issue). */
  certificateId: string;
  /**
   * The six BR-009 fields: `certificate` from the issue answer, or a valid verification result's. Checked
   * again, and only those six are read: anything else on the object (salt, assessment id, feedback) is never
   * rendered.
   */
  certificate: CertificateSummary;
  /** 1 when the sheet is the page's main content; 2 (default) inside a page that has its own h1. */
  headingLevel?: 1 | 2;
  className?: string;
};

/**
 * The certificate as a document: the sheet a candidate keeps, prints or saves as PDF from the browser
 * (ADR 0004, BR-008, BR-009). Server component, no client code. Dark on screen like the rest of the app;
 * printed, it re-maps its own colour tokens to dark ink on white (`globals.css`), the QR Code's link
 * included, and keeps itself on one page. The rest of the page is the caller's: mark it `print:hidden`.
 *
 * Fails closed: throws, rendering nothing, on a malformed id, on a summary outside the contract (a score
 * outside 0 to 100, an unknown track, a name of only spaces) and when `PUBLIC_ORIGIN` is missing. Render it
 * only during dynamic rendering, never in a prerendered page. A client screen renders
 * `CertificateDocumentView` with the origin its server page read.
 */
export function CertificateDocument(props: CertificateDocumentProps) {
  const origin = publicOrigin();
  if (origin === null) {
    throw new Error("PUBLIC_ORIGIN is missing or invalid; the certificate QR Code cannot be built.");
  }
  return <CertificateDocumentView {...props} origin={origin} />;
}
