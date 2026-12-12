"use client";

import { Copy } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import type { ReportCertificate } from "@/schemas/assessment";
import { qrCodeSvg } from "@/utils/qrCodeSvg";

// Same wording as CertificateQrCode, which is server only (it reads PUBLIC_ORIGIN) and cannot be imported here.
const QR_CODE_LABEL = "QR Code que abre a página de verificação deste certificado";

/** Black on white whatever the theme, drawn locally from a link the web server built (never from the browser). */
function VerificationQrCode({ url }: { url: string }) {
  const { size, path } = qrCodeSvg(url);
  return (
    <svg
      role="img"
      aria-label={QR_CODE_LABEL}
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
      className="size-40 shrink-0"
    >
      <title>{QR_CODE_LABEL}</title>
      <rect width={size} height={size} fill="#ffffff" />
      <path d={path} fill="#000000" />
    </svg>
  );
}

type CertificateBlockProps = { certificate: ReportCertificate };

/** The issued certificate: its QR Code, its public link and a copy button. No link configured: no QR Code. */
export function CertificateBlock({ certificate }: CertificateBlockProps) {
  const { verificationUrl } = certificate;

  async function copyLink(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Link copiado.");
    } catch {
      toast.error("Não foi possível copiar. Selecione o link e copie.");
    }
  }

  return (
    <section
      aria-labelledby="report-certificate"
      className="flex flex-col gap-4 rounded-lg border border-border p-4 sm:flex-row sm:items-center sm:gap-6"
    >
      {verificationUrl && <VerificationQrCode url={verificationUrl} />}
      <div className="flex min-w-0 flex-col gap-2">
        <h2 id="report-certificate" className="text-base font-medium">
          Certificado emitido
        </h2>
        {verificationUrl ? (
          <>
            <p className="text-sm text-muted-foreground">
              Quem abrir este link ou ler o QR Code confere seu certificado, sem precisar de conta.
            </p>
            <a
              href={verificationUrl}
              className="font-mono text-xs break-all underline underline-offset-4 hover:no-underline"
            >
              {verificationUrl}
            </a>
            <Button variant="outline" onClick={() => void copyLink(verificationUrl)} className="h-11 w-fit sm:h-9">
              <Copy aria-hidden />
              Copiar link
            </Button>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">
            O link de verificação ainda não está disponível. Tente de novo em alguns minutos.
          </p>
        )}
      </div>
    </section>
  );
}
