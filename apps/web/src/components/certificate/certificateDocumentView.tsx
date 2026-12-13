import { CircleCheck } from "lucide-react";
import { useId } from "react";

import { CERTIFICATE_DOCUMENT_COPY as COPY } from "@/constants/certificateDocument";
import { cn } from "@/lib/utils";
import type { CertificateSummary } from "@/schemas/certificateVerification";
import { certificateVerificationUrl, isCertificateId } from "@/utils/certificateVerification";
import { formatIssueDate, TRACK_LABELS, toCertificateSummary } from "@/utils/certificateSummary";

import { CertificateQrCodeView } from "./certificateQrCodeView";

export type VerifiedBanner = {
  /** Heading id when the verified status is the page's primary heading (e.g. `VERIFICATION_TITLE_ID`). */
  id: string;
  /** Highlighted validity label (e.g. "Certificado válido"). */
  title: string;
  /** Verification integrity note shown in place of the sheet's generic instructions (D-10). */
  integrity: string;
  /** Scope limits note shown under the identifier (D-10). */
  limits: string;
};

type CertificateDocumentViewProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored (`certificateHash` on issue). */
  certificateId: string;
  /**
   * The three BR-009 fields (name, track, issue time — no scores): checked again here, and only those three
   * are read. Anything else on the object (scores, salt, assessment id, feedback) is never rendered.
   */
  certificate: CertificateSummary;
  /** The configured public origin (`PUBLIC_ORIGIN`, read on the server): never a request's host. */
  origin: string | null;
  /** 1 when the sheet is the page's main content; 2 (default) inside a page that has its own h1. */
  headingLevel?: 1 | 2;
  /** When shown on the public verification page, highlights the valid status on the certificate sheet. */
  verified?: VerifiedBanner;
  className?: string;
};

const HEADINGS = { 1: ["h1", "h2"], 2: ["h2", "h3"] } as const;

/**
 * The certificate sheet (BR-008, BR-009): candidate name, track, issue date (UTC), identifier, QR Code and
 * verification link — never any score (scores stay private to the candidate's own report). Used both on the
 * candidate's results page and, with `verified` highlighted, on the public verification page.
 */
export function CertificateDocumentView({
  certificateId,
  certificate,
  origin,
  headingLevel = 2,
  verified,
  className,
}: CertificateDocumentViewProps) {
  const generatedId = useId();
  if (!isCertificateId(certificateId)) throw new Error("A certificate id must be 64 lowercase hex characters.");
  const summary = toCertificateSummary(certificate);
  if (summary === null) throw new Error("The certificate summary is outside the BR-009 contract.");
  const url = origin === null ? null : certificateVerificationUrl(origin, certificateId);
  const { candidateName, track, issuedAt } = summary;
  const [Title, Section] = HEADINGS[headingLevel];
  const headingId = verified ? verified.id : generatedId;

  return (
    <article
      data-slot="certificate-document"
      aria-labelledby={headingId}
      className={cn(
        "mx-auto flex w-full max-w-3xl flex-col gap-8 rounded-xl border border-border bg-card p-6 text-card-foreground sm:gap-10 sm:p-10",
        "print:max-w-none print:break-inside-avoid print:gap-8 print:rounded-none print:p-[12mm]",
        className,
      )}
    >
      <header className="flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
        <div className="flex flex-col gap-1">
          <p className="text-lg font-semibold tracking-tight" translate="no">
            attest.ai
          </p>
          {verified ? <p className="text-sm font-medium text-muted-foreground">{COPY.title}</p> : null}
        </div>
        {verified ? (
          <Title
            id={headingId}
            className="inline-flex w-fit items-center gap-2 rounded-full bg-success-muted px-3.5 py-1.5 text-sm font-semibold text-success"
          >
            <CircleCheck aria-hidden="true" className="size-4 shrink-0" />
            {verified.title}
          </Title>
        ) : (
          <Title id={headingId} className="text-sm font-medium text-muted-foreground">
            {COPY.title}
          </Title>
        )}
      </header>

      <div className="flex flex-col gap-3">
        {/* <bdi>: a right-to-left or mixed name cannot reorder the sentence after it. Never translated. */}
        <p
          className="font-serif text-3xl leading-tight font-medium text-balance [overflow-wrap:anywhere] sm:text-4xl"
          translate="no"
        >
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

      <section
        aria-labelledby={`${generatedId}-verification`}
        className={cn(
          "grid gap-6 border-t border-border pt-6",
          url ? "sm:grid-cols-[1fr_auto] sm:gap-10 print:grid-cols-[1fr_auto] print:gap-10" : undefined,
        )}
      >
        <div className="flex min-w-0 flex-col gap-3">
          <Section id={`${generatedId}-verification`} className="text-sm font-medium">
            {COPY.verification}
          </Section>
          <p className="max-w-prose text-sm text-pretty text-muted-foreground">
            {verified ? verified.integrity : COPY.howToVerify}
          </p>
          <dl className="flex flex-col gap-1 text-xs">
            <dt className="text-muted-foreground">{COPY.identifier}</dt>
            <dd className="font-mono break-all text-balance" translate="no">
              {certificateId}
            </dd>
          </dl>
          <p className="max-w-prose text-xs text-pretty text-muted-foreground">
            {verified ? verified.limits : COPY.limits}
          </p>
        </div>
        {url ? (
          <CertificateQrCodeView url={url} className="justify-self-center sm:justify-self-end print:justify-self-end" />
        ) : null}
      </section>
    </article>
  );
}
