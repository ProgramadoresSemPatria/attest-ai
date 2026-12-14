"use client";

import { Copy } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import type { IssuedCertificate } from "@/schemas/certificateIssue";
import { TRACK_LABELS } from "@/utils/certificateSummary";
import { certificateVerificationUrl } from "@/utils/certificateVerification";

type CertificateBlockProps = { issued: IssuedCertificate; origin: string };

export function CertificateBlock({ issued, origin }: CertificateBlockProps) {
  const { certificateHash, certificate } = issued;
  const verificationUrl = certificateVerificationUrl(origin, certificateHash);
  const date = new Date(certificate.issuedAt);
  const profile = new URLSearchParams({
    startTask: "CERTIFICATION_NAME",
    name: TRACK_LABELS[certificate.track],
    organizationName: "attest.ai",
    issueYear: String(date.getUTCFullYear()),
    issueMonth: String(date.getUTCMonth() + 1),
    certId: certificateHash,
    certUrl: verificationUrl,
  });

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
      <a target="_blank" rel="noopener noreferrer" className="w-fit py-2 text-sm underline underline-offset-4"
        href={`https://www.linkedin.com/sharing/share-offsite/?url=${encodeURIComponent(verificationUrl)}`}>
        Compartilhar no LinkedIn
      </a>
      <a target="_blank" rel="noopener noreferrer" className="w-fit py-2 text-sm underline underline-offset-4"
        href={`https://www.linkedin.com/profile/add?${profile}`}>
        Adicionar a Licenças e certificados no LinkedIn
      </a>
    </div>
  );
}
