"use client";

import { Copy } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";

type CertificateBlockProps = {
  /** The public verification link, built from `PUBLIC_ORIGIN` and the certificate FastAPI issued. */
  verificationUrl: string;
};

/**
 * The issued certificate's public link and a copy button. The QR Code is drawn once, on the certificate
 * sheet below it (`CertificateDocumentView`), so it is not repeated here.
 */
export function CertificateBlock({ verificationUrl }: CertificateBlockProps) {
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(verificationUrl);
      toast.success(COPY.linkCopied);
    } catch {
      toast.error(COPY.linkNotCopied);
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="text-sm text-pretty text-muted-foreground">{COPY.certificateLinkIntro}</p>
      <a href={verificationUrl} className="font-mono text-xs break-all underline underline-offset-4 hover:no-underline">
        {verificationUrl}
      </a>
      <Button variant="outline" onClick={() => void copyLink()} className="h-11 w-fit sm:h-9">
        <Copy aria-hidden="true" />
        {COPY.copyLink}
      </Button>
    </div>
  );
}
