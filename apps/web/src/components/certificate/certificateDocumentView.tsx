import { useId } from "react";

import { WordmarkText } from "@/components/header/wordmark";
import { CERTIFICATE_DOCUMENT_COPY as COPY } from "@/constants/certificateDocument";
import { cn } from "@/lib/utils";
import type { CertificateSummary } from "@/schemas/certificateVerification";
import { certificateVerificationUrl, isCertificateId } from "@/utils/certificateVerification";
import { formatIssueDate, TRACK_LABELS, toCertificateSummary } from "@/utils/certificateSummary";

import { CertificateQrCodeView } from "./certificateQrCodeView";

type CertificateDocumentViewProps = {
  /** The certificate hash: 64 lowercase hex characters, exactly as stored (`certificateHash` on issue). */
  certificateId: string;
  /**
   * The six BR-009 fields: `certificate` from the issue answer, or a valid verification result's. Checked
   * again here, and only those six are read: anything else on the object (salt, assessment id, feedback)
   * is never rendered.
   */
  certificate: CertificateSummary;
  /** The configured public origin (`PUBLIC_ORIGIN`, read on the server): never a request's host. */
  origin: string;
  /** 1 when the sheet is the page's main content; 2 (default) inside a page that has its own h1. */
  headingLevel?: 1 | 2;
  className?: string;
};

const HEADINGS = { 1: ["h1", "h2"], 2: ["h2", "h3"] } as const;

/**
 * The certificate sheet with the public origin passed in, and no server import: what `CertificateDocument`
 * renders on the server, and what a client screen renders with the origin its server page read from
 * `PUBLIC_ORIGIN`. Same contract and same failures, plus a malformed origin.
 */
export function CertificateDocumentView({
  certificateId,
  certificate,
  origin,
  headingLevel = 2,
  className,
}: CertificateDocumentViewProps) {
  const titleId = useId();
  if (!isCertificateId(certificateId)) throw new Error("A certificate id must be 64 lowercase hex characters.");
  const summary = toCertificateSummary(certificate);
  if (summary === null) throw new Error("The certificate summary is outside the BR-009 contract.");
  const url = certificateVerificationUrl(origin, certificateId);
  const { candidateName, track, issuedAt } = summary;
  const nameLength = [...candidateName].length;
  const [Title, Section] = HEADINGS[headingLevel];

  return (
    <article
      data-slot="certificate-document"
      aria-labelledby={titleId}
      className={cn("certificate-sheet", className)}
    >
      <header className="certificate-heading">
        <WordmarkText />
        <Title id={titleId}>{COPY.title}</Title>
      </header>

      <div className="certificate-recipient" data-length={nameLength > 60 ? "long" : nameLength > 25 ? "medium" : "short"}>
        <p>{COPY.introduction}</p>
        <p className="certificate-name" translate="no">
          <bdi>{candidateName}</bdi>
        </p>
        <p>{COPY.statement}</p>
        <p className="certificate-track" translate="no" lang="en">
          {TRACK_LABELS[track]}
        </p>
        <p className="certificate-date">
          {COPY.issuedAt} <time dateTime={issuedAt}>{formatIssueDate(issuedAt)}</time> (UTC)
        </p>
      </div>

      <section aria-labelledby={`${titleId}-verification`} className="certificate-verification">
        <Section id={`${titleId}-verification`}>{COPY.verification}</Section>
        <p>{COPY.howToVerify}</p>
        <dl>
          <dt>{COPY.identifier}</dt>
          <dd className="font-mono" translate="no">{certificateId}</dd>
        </dl>
        <p className="certificate-limits">{COPY.limits}</p>
        <CertificateQrCodeView url={url} />
      </section>
    </article>
  );
}
