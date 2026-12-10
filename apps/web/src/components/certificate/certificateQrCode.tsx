import { cn } from "@/lib/utils";
import { publicOrigin } from "@/server/utils/publicOrigin";
import { certificateVerificationUrl } from "@/utils/certificateVerification";
import { qrCodeSvg } from "@/utils/qrCodeSvg";

export const CERTIFICATE_QR_CODE_LABEL = "QR Code que abre a página de verificação deste certificado";

type CertificateQrCodeProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored. */
  certificateId: string;
  className?: string;
};

/**
 * A QR Code and a plain link to a certificate's public verification page (ADR 0004, BR-008). Server
 * component: the origin comes from `PUBLIC_ORIGIN`, never from the request. Encodes only the URL.
 * Black on white whatever the theme, drawn as SVG content rather than a CSS background, so it survives
 * printing. Throws when the id or the origin is invalid: no code is better than one that points nowhere.
 * Render it only during dynamic rendering (after `await connection()` or a request-time read): in a
 * prerendered page, `PUBLIC_ORIGIN` would be the build machine's value, frozen into the HTML.
 */
export function CertificateQrCode({ certificateId, className }: CertificateQrCodeProps) {
  const origin = publicOrigin();
  if (origin === null) {
    throw new Error("PUBLIC_ORIGIN is missing or invalid; the certificate QR Code cannot be built.");
  }
  const url = certificateVerificationUrl(origin, certificateId);
  const { size, path } = qrCodeSvg(url);

  return (
    <figure className={cn("flex w-fit flex-col items-center gap-2", className)}>
      <svg
        role="img"
        aria-label={CERTIFICATE_QR_CODE_LABEL}
        viewBox={`0 0 ${size} ${size}`}
        shapeRendering="crispEdges"
        className="size-48 print:size-[4cm]"
      >
        <title>{CERTIFICATE_QR_CODE_LABEL}</title>
        <rect width={size} height={size} fill="#ffffff" />
        <path d={path} fill="#000000" />
      </svg>
      <figcaption className="max-w-48 text-center text-xs print:max-w-[4cm]">
        <a
          href={url}
          className="font-mono break-all text-foreground underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          {url}
        </a>
      </figcaption>
    </figure>
  );
}
