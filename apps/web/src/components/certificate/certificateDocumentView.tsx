import { CircleCheck } from "lucide-react";
import { useId } from "react";

import { WordmarkText } from "@/components/header/wordmark";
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
  const nameLength = [...candidateName].length;
  const [Title, Section] = HEADINGS[headingLevel];
  const headingId = verified ? verified.id : generatedId;

  return (
    <article
      data-slot="certificate-document"
      aria-labelledby={headingId}
      className={cn("certificate-sheet", className)}
    >
      <header className="certificate-heading">
        <WordmarkText />
        {verified ? (
          <>
            <Title id={headingId} className="certificate-status">
              <CircleCheck aria-hidden="true" className="size-4" />
              {verified.title}
            </Title>
            <p className="certificate-title">{COPY.title}</p>
          </>
        ) : (
          <Title id={headingId} className="certificate-title">{COPY.title}</Title>
        )}
      </header>

      <div className="certificate-recipient" data-length={nameLength > 60 ? "long" : nameLength > 25 ? "medium" : "short"}>
        <p>{COPY.introduction}</p>
        <p className="certificate-name" translate="no">
          <bdi>{candidateName}</bdi>
        </p>
        <dl>
          <div>
            <dt>{COPY.statement}</dt>
            <dd className="certificate-track" translate="no" lang="en">
              {TRACK_LABELS[track]}
            </dd>
          </div>
          <div className="certificate-date">
            <dt className="inline">{COPY.issuedAt}</dt>{" "}
            <dd className="inline"><time dateTime={issuedAt}>{formatIssueDate(issuedAt)}</time> (UTC)</dd>
          </div>
        </dl>
      </div>

      <section aria-labelledby={`${headingId}-verification`} className="certificate-verification">
        <Section id={`${headingId}-verification`}>{COPY.verification}</Section>
        <p>{verified ? verified.integrity : COPY.howToVerify}</p>
        <dl>
          <dt>{COPY.identifier}</dt>
          <dd className="font-mono" translate="no">{certificateId}</dd>
        </dl>
        <p className="certificate-limits">{verified ? verified.limits : COPY.limits}</p>
        {url ? <CertificateQrCodeView url={url} /> : null}
      </section>
    </article>
  );
}
