import { CircleCheck, CircleX, CloudOff, SearchX, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Card, CardContent } from "@/components/ui/card";
import { VERIFICATION_COPY, VERIFICATION_TITLE_ID } from "@/constants/certificateVerification";
import { cn } from "@/lib/utils";
import type { CertificateSummary, CertificateVerificationResult } from "@/schemas/certificateVerification";
import { formatIssueDate, SCORE_MAX, TRACK_LABELS } from "@/utils/certificateSummary";

const SCORES = [
  { key: "technicalScore", label: "Competência técnica" },
  { key: "reasoningScore", label: "Raciocínio" },
  { key: "independenceScore", label: "Independence Score" },
] as const satisfies ReadonlyArray<{ key: keyof CertificateSummary; label: string }>;

type CertificateVerificationViewProps = {
  result: CertificateVerificationResult;
  /** Where "Tentar de novo" points: this page's own path, built by the caller from the id as received. */
  retryHref?: string;
};

/**
 * The public verification page's content (BR-009), for a recruiter with no account. Server component,
 * no client code. Shows only the six summary fields, read one by one: anything else on the result (salt,
 * assessment id, feedback, provider data) is never read, so it can never be rendered. Invalid, not found
 * and unavailable show no certificate data at all. Copy describes record integrity checked by attest.ai,
 * never authenticity or identity (ADR 0004, D-10).
 */
export function CertificateVerificationView({ result, retryHref }: CertificateVerificationViewProps) {
  switch (result.status) {
    case "valid":
      return <ValidCertificate certificate={result.certificate} />;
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

/** The page frame: the wordmark above one card, mobile first (the page is opened from a QR Code). */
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
  success: "text-success",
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

function ValidCertificate({ certificate }: { certificate: CertificateSummary }) {
  const { candidateName, track, issuedAt } = certificate;
  return (
    <VerificationFrame>
      <header className="flex flex-col gap-4">
        <Title icon={CircleCheck} tone="success">
          {VERIFICATION_COPY.valid.title}
        </Title>
        {/* <bdi>: a right-to-left or mixed name cannot reorder the text around it. Never translated. */}
        <p className="font-serif text-2xl font-medium break-words text-foreground" translate="no">
          <bdi>{candidateName}</bdi>
        </p>
      </header>

      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="text-muted-foreground">Trilha</dt>
        <dd translate="no">{TRACK_LABELS[track]}</dd>
        <dt className="text-muted-foreground">Emitido em</dt>
        <dd>
          <time dateTime={issuedAt}>{formatIssueDate(issuedAt)}</time>
        </dd>
      </dl>

      <section aria-labelledby="certificate-scores-title" className="flex flex-col gap-3">
        <h2 id="certificate-scores-title" className="text-sm font-medium">
          Pontuações <span className="font-normal text-muted-foreground">(de 0 a {SCORE_MAX})</span>
        </h2>
        <dl className="flex flex-col gap-3">
          {SCORES.map(({ key, label }) => (
            <Score key={key} label={label} value={certificate[key]} />
          ))}
        </dl>
      </section>

      <footer className="flex flex-col gap-2 border-t border-border pt-4 text-xs text-pretty text-muted-foreground">
        <p>{VERIFICATION_COPY.valid.integrity}</p>
        <p>{VERIFICATION_COPY.valid.limits}</p>
      </footer>
    </VerificationFrame>
  );
}

/** One score: label and number as text; the bar is decoration (one blue for every score, never red-to-green). */
function Score({ label, value }: { label: string; value: number }) {
  return (
    // A <dl> group holds only <dt> and <dd>: the number and the bar both live in the <dd>.
    <div className="relative flex flex-col gap-1.5 text-sm">
      <dt className="pr-12">{label}</dt>
      <dd>
        <span className="absolute top-0 right-0 font-mono tabular-nums">
          {value}
          <span className="sr-only"> de {SCORE_MAX}</span>
        </span>
        <span aria-hidden="true" className="block h-1.5 overflow-hidden rounded-full bg-muted">
          <span className="block h-full rounded-full bg-chart-1" style={{ width: `${(value / SCORE_MAX) * 100}%` }} />
        </span>
      </dd>
    </div>
  );
}
