import { useId } from "react";

import { CERTIFICATE_DOCUMENT_COPY as COPY } from "@/constants/certificateDocument";
import { cn } from "@/lib/utils";
import type { CertificateSummary } from "@/schemas/certificateVerification";
import { isCertificateId } from "@/utils/certificateVerification";
import { formatIssueDate, SCORE_LABELS, SCORE_MAX, TRACK_LABELS, toCertificateSummary } from "@/utils/certificateSummary";

import { CertificateQrCode } from "./certificateQrCode";

type CertificateDocumentProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored (`certificateHash` on issue). */
  certificateId: string;
  /**
   * The six BR-009 fields: `certificate` from the issue answer, or a valid verification result's. Checked
   * again here, and only those six are read: anything else on the object (salt, assessment id, feedback)
   * is never rendered.
   */
  certificate: CertificateSummary;
  /** 1 when the sheet is the page's main content; 2 (default) inside a page that has its own h1. */
  headingLevel?: 1 | 2;
  className?: string;
};

const HEADINGS = { 1: ["h1", "h2"], 2: ["h2", "h3"] } as const;

/**
 * The certificate as a document: the sheet a candidate keeps, prints or saves as PDF from the browser
 * (ADR 0004, BR-008, BR-009). Server component, no client code. Dark on screen like the rest of the app;
 * printed, it re-maps its own colour tokens to dark ink on white (`globals.css`), the QR Code's link
 * included, and keeps itself on one page. The rest of the page is the caller's: mark it `print:hidden`.
 *
 * Fails closed: throws, rendering nothing, on a malformed id, on a summary outside the contract (a score
 * outside 0 to 100, an unknown track, a name of only spaces) and, through `CertificateQrCode`, when
 * `PUBLIC_ORIGIN` is missing. For the same reason as that component, render it only during dynamic
 * rendering, never in a prerendered page.
 */
export function CertificateDocument({ certificateId, certificate, headingLevel = 2, className }: CertificateDocumentProps) {
  const titleId = useId();
  if (!isCertificateId(certificateId)) throw new Error("A certificate id must be 64 lowercase hex characters.");
  const summary = toCertificateSummary(certificate);
  if (summary === null) throw new Error("The certificate summary is outside the BR-009 contract.");
  const { candidateName, track, issuedAt } = summary;
  const [Title, Section] = HEADINGS[headingLevel];

  return (
    <article
      data-slot="certificate-document"
      aria-labelledby={titleId}
      className={cn(
        "mx-auto flex w-full max-w-3xl flex-col gap-8 rounded-xl border border-border bg-card p-6 text-card-foreground sm:gap-10 sm:p-10",
        "print:max-w-none print:break-inside-avoid print:gap-8 print:rounded-none print:p-[12mm]",
        className,
      )}
    >
      <header className="flex flex-col gap-1 border-b border-border pb-5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6">
        <p className="text-lg font-semibold tracking-tight" translate="no">
          attest.ai
        </p>
        <Title id={titleId} className="text-sm font-medium text-muted-foreground">
          {COPY.title}
        </Title>
      </header>

      <div className="flex flex-col gap-3">
        {/* <bdi>: a right-to-left or mixed name cannot reorder the sentence after it. Never translated. */}
        <p className="font-serif text-3xl leading-tight font-medium text-balance [overflow-wrap:anywhere] sm:text-4xl" translate="no">
          <bdi>{candidateName}</bdi>
        </p>
        <p className="text-base text-pretty text-muted-foreground">{COPY.statement}</p>
      </div>

      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm sm:flex sm:gap-x-10">
        <div className="contents sm:flex sm:flex-col sm:gap-1">
          <dt className="text-muted-foreground">{COPY.track}</dt>
          <dd className="font-medium" translate="no">
            {TRACK_LABELS[track]}
          </dd>
        </div>
        <div className="contents sm:flex sm:flex-col sm:gap-1">
          <dt className="text-muted-foreground">{COPY.issuedAt}</dt>
          <dd className="font-medium">
            <time dateTime={issuedAt}>{formatIssueDate(issuedAt)}</time>{" "}
            <span className="font-normal text-muted-foreground">(UTC)</span>
          </dd>
        </div>
      </dl>

      <section aria-labelledby={`${titleId}-scores`} className="flex flex-col gap-4">
        <Section id={`${titleId}-scores`} className="text-sm font-medium">
          {COPY.scores} <span className="font-normal text-muted-foreground">(de 0 a {SCORE_MAX})</span>
        </Section>
        <dl className="grid gap-5 sm:grid-cols-3 sm:gap-8 print:grid-cols-3 print:gap-8">
          {SCORE_LABELS.map(({ key, label }) => (
            <Score key={key} label={label} value={summary[key]} />
          ))}
        </dl>
      </section>

      <section
        aria-labelledby={`${titleId}-verification`}
        className="grid gap-6 border-t border-border pt-6 sm:grid-cols-[1fr_auto] sm:gap-10 print:grid-cols-[1fr_auto] print:gap-10"
      >
        <div className="flex min-w-0 flex-col gap-3">
          <Section id={`${titleId}-verification`} className="text-sm font-medium">
            {COPY.verification}
          </Section>
          <p className="max-w-prose text-sm text-pretty text-muted-foreground">{COPY.howToVerify}</p>
          <dl className="flex flex-col gap-1 text-xs">
            <dt className="text-muted-foreground">{COPY.identifier}</dt>
            <dd className="font-mono break-all text-balance" translate="no">
              {certificateId}
            </dd>
          </dl>
          <p className="max-w-prose text-xs text-pretty text-muted-foreground">{COPY.limits}</p>
        </div>
        <CertificateQrCode certificateId={certificateId} className="justify-self-center sm:justify-self-end print:justify-self-end" />
      </section>
    </article>
  );
}

/** One score: label and number as text; the bar is decoration (one blue for every score, BR-005). */
function Score({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col gap-2">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex flex-col gap-2">
        <span className="font-mono text-3xl leading-none tabular-nums">
          {value}
          <span className="sr-only"> de {SCORE_MAX}</span>
        </span>
        <span aria-hidden="true" className="block h-1 overflow-hidden rounded-full bg-muted">
          <span className="block h-full rounded-full bg-chart-1" style={{ width: `${(value / SCORE_MAX) * 100}%` }} />
        </span>
      </dd>
    </div>
  );
}
