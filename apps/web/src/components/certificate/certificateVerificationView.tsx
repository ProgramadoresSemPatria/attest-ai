import { CircleX, CloudOff, SearchX, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { CertificateDocumentView } from "@/components/certificate/certificateDocumentView";
import { Card, CardContent } from "@/components/ui/card";
import { VERIFICATION_COPY, VERIFICATION_TITLE_ID } from "@/constants/certificateVerification";
import { cn } from "@/lib/utils";
import type { CertificateVerificationResult } from "@/schemas/certificateVerification";
import { isCertificateId } from "@/utils/certificateVerification";

type CertificateVerificationViewProps = {
  result: CertificateVerificationResult;
  /** The 64 lowercase hex certificate identifier, shown on the valid certificate sheet. */
  certificateId?: string;
  /** Configured `PUBLIC_ORIGIN` read on the server, used to draw the QR Code and verification link. */
  origin?: string | null;
  /** Where "Tentar de novo" points: this page's own path, built by the caller from the id as received. */
  retryHref?: string;
};

/**
 * The public verification page's content (BR-009), for a recruiter with no account. Server component,
 * no client code. A valid certificate renders the same visual model as `CertificateDocumentView` with the
 * valid status highlighted, showing name, track, issue date, identifier and QR Code — never any score.
 * Invalid, not found and unavailable show no certificate data at all.
 */
export function CertificateVerificationView({
  result,
  certificateId,
  origin = null,
  retryHref,
}: CertificateVerificationViewProps) {
  switch (result.status) {
    case "valid":
      if (!certificateId || !isCertificateId(certificateId)) {
        return (
          <StatusFrame icon={CloudOff} tone="muted" title={VERIFICATION_COPY.unavailable.title}>
            <Description>{VERIFICATION_COPY.unavailable.description}</Description>
          </StatusFrame>
        );
      }
      return (
        <main
          aria-labelledby={VERIFICATION_TITLE_ID}
          className="flex flex-1 flex-col items-center px-4 py-10 sm:justify-center sm:py-16"
        >
          <CertificateDocumentView
            certificateId={certificateId}
            certificate={result.certificate}
            origin={origin}
            headingLevel={1}
            verified={{
              id: VERIFICATION_TITLE_ID,
              title: VERIFICATION_COPY.valid.title,
              integrity: VERIFICATION_COPY.valid.integrity,
              limits: VERIFICATION_COPY.valid.limits,
            }}
          />
        </main>
      );
    case "invalid":
      return (
        <StatusFrame icon={CircleX} tone="destructive" title={VERIFICATION_COPY.invalid.title}>
          <Description>{VERIFICATION_COPY.invalid.description}</Description>
        </StatusFrame>
      );
    case "not_found":
      return (
        <StatusFrame icon={SearchX} tone="muted" title={VERIFICATION_COPY.not_found.title}>
          <Description>{VERIFICATION_COPY.not_found.description}</Description>
        </StatusFrame>
      );
    case "unavailable":
      return (
        <StatusFrame icon={CloudOff} tone="muted" title={VERIFICATION_COPY.unavailable.title}>
          <Description>{VERIFICATION_COPY.unavailable.description}</Description>
          {retryHref ? (
            // A full page load, not a client navigation: the retry must run the verification again.
            <a
              href={retryHref}
              className="self-start text-sm font-medium text-foreground underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              {VERIFICATION_COPY.unavailable.retry}
            </a>
          ) : null}
        </StatusFrame>
      );
  }
}

/** The page frame for non-valid outcomes and loading skeleton, mobile first (opened from a QR Code). */
export function VerificationFrame({ children }: { children: ReactNode }) {
  return (
    <main aria-labelledby={VERIFICATION_TITLE_ID} className="flex flex-1 flex-col items-center px-4 py-10 sm:justify-center sm:py-16">
      <div className="flex w-full max-w-md flex-col gap-6">
        <p className="text-center text-xl font-semibold tracking-tight">attest.ai</p>
        <Card className="sm:[--card-spacing:--spacing(6)]">
          <CardContent className="flex flex-col gap-6">{children}</CardContent>
        </Card>
      </div>
    </main>
  );
}

const TONES = {
  destructive: "text-destructive",
  muted: "text-muted-foreground",
} as const;

function Title({ icon: Icon, tone, children }: { icon: LucideIcon; tone: keyof typeof TONES; children: string }) {
  return (
    <h1 id={VERIFICATION_TITLE_ID} className="flex items-center gap-2 text-xl font-semibold tracking-tight text-balance">
      <Icon aria-hidden="true" className={cn("size-5 shrink-0", TONES[tone])} />
      {children}
    </h1>
  );
}

function Description({ children }: { children: string }) {
  return <p className="text-sm text-pretty text-muted-foreground">{children}</p>;
}

function StatusFrame({
  icon,
  tone,
  title,
  children,
}: {
  icon: LucideIcon;
  tone: keyof typeof TONES;
  title: string;
  children: ReactNode;
}) {
  return (
    <VerificationFrame>
      <Title icon={icon} tone={tone}>
        {title}
      </Title>
      {children}
    </VerificationFrame>
  );
}
