import { publicOrigin } from "@/server/utils/publicOrigin";
import { certificateVerificationUrl } from "@/utils/certificateVerification";

import { CertificateQrCodeView } from "./certificateQrCodeView";

export { CERTIFICATE_QR_CODE_LABEL } from "./certificateQrCodeView";

type CertificateQrCodeProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored. */
  certificateId: string;
  className?: string;
};

/**
 * A QR Code and a plain link to a certificate's public verification page (ADR 0004, BR-008). Server
 * component: the origin comes from `PUBLIC_ORIGIN`, never from the request. Throws when the id or the origin
 * is invalid: no code is better than one that points nowhere. Render it only during dynamic rendering (after
 * `await connection()` or a request-time read): in a prerendered page, `PUBLIC_ORIGIN` would be the build
 * machine's value, frozen into the HTML. A client screen renders `CertificateQrCodeView` instead.
 */
export function CertificateQrCode({ certificateId, className }: CertificateQrCodeProps) {
  const origin = publicOrigin();
  if (origin === null) {
    throw new Error("PUBLIC_ORIGIN is missing or invalid; the certificate QR Code cannot be built.");
  }
  return <CertificateQrCodeView url={certificateVerificationUrl(origin, certificateId)} className={className} />;
}
