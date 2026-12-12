import { cn } from "@/lib/utils";
import { qrCodeSvg } from "@/utils/qrCodeSvg";

export const CERTIFICATE_QR_CODE_LABEL = "QR Code que abre a página de verificação deste certificado";

type CertificateQrCodeViewProps = {
  /** The verification page's absolute URL, from `certificateVerificationUrl`: never built from a request. */
  url: string;
  className?: string;
};

/**
 * The drawing behind `CertificateQrCode`, with no server import, so a client screen can render it with the
 * URL its server page built from `PUBLIC_ORIGIN`. Encodes only the URL. Black on white whatever the theme,
 * drawn as SVG content rather than a CSS background, so it survives printing.
 */
export function CertificateQrCodeView({ url, className }: CertificateQrCodeViewProps) {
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
