"use client";

import { CandidateNameForm } from "@/components/account/candidateNameForm";
import { CertificateDocumentView } from "@/components/certificate/certificateDocumentView";
import { PrintCertificateButton } from "@/components/certificate/printCertificateButton";
import { FormError } from "@/components/common/formError";
import { CertificateBlock } from "@/components/results/certificateBlock";
import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import { useIssueCertificate } from "@/hooks/useIssueCertificate";
import { describeIssueOutcome } from "@/utils/certificateIssue";
import { certificateVerificationUrl } from "@/utils/certificateVerification";
import { getErrorMessage } from "@/utils/errorMessage";

type CertificatePanelProps = {
  assessmentId: string;
  /** `PUBLIC_ORIGIN` as the server page read it, or null when it is missing: then no sheet is drawn. */
  origin: string | null;
};

/**
 * The certificate block of a passed assessment. Issues only when the candidate asks (BR-008): FastAPI
 * decides ownership, eligibility and the name, and asking again returns the same certificate. Reuses the
 * issue hook, its outcome mapping and the name form; draws the issued certificate with the sheet.
 *
 * The name: an account without one is asked for it at issue, when FastAPI refuses for that reason (as the
 * name route documents). Collecting it earlier (a sign-up field or a name screen) is still an open product
 * decision, and nothing here settles it.
 */
export function CertificatePanel({ assessmentId, origin }: CertificatePanelProps) {
  const issue = useIssueCertificate();
  const outcome = issue.data ? describeIssueOutcome(issue.data) : null;
  const request = () => issue.mutate({ assessmentId });

  if (outcome?.kind === "certificate") {
    const { certificateHash, certificate } = outcome.certificate;
    return (
      <section aria-labelledby="results-certificate-title" className="flex flex-col gap-4">
        <div
          data-results-report
          className="flex flex-col gap-4 rounded-lg border border-border p-4 sm:flex-row sm:items-start sm:justify-between"
        >
          <div className="flex min-w-0 flex-col gap-2">
            <h2 id="results-certificate-title" className="text-base font-medium">
              {COPY.certificateIssued}
            </h2>
            <p className="text-sm text-muted-foreground">{outcome.message}</p>
            {origin ? <CertificateBlock verificationUrl={certificateVerificationUrl(origin, certificateHash)} /> : null}
          </div>
          {origin ? <PrintCertificateButton className="h-11 self-start sm:h-9" /> : null}
        </div>
        {origin ? (
          <CertificateDocumentView certificateId={certificateHash} certificate={certificate} origin={origin} />
        ) : (
          <p role="alert" className="text-sm">
            {COPY.originMissing}
          </p>
        )}
      </section>
    );
  }

  return (
    <section
      data-results-report
      aria-labelledby="results-certificate-title"
      className="flex flex-col gap-4 rounded-lg border border-border p-4"
    >
      <h2 id="results-certificate-title" className="text-base font-medium">
        {COPY.certificate}
      </h2>
      <p className="text-sm text-pretty text-muted-foreground">{COPY.certificateIntro}</p>
      {outcome?.kind === "refusal" ? (
        <p role="alert" className="text-sm text-pretty">
          {outcome.message}
        </p>
      ) : null}
      {outcome?.kind === "refusal" && outcome.fix === "save_name" ? (
        <div className="flex flex-col gap-4 border-t border-border pt-4">
          <p className="text-sm text-pretty">{COPY.nameIntro}</p>
          <CandidateNameForm onSaved={request} />
        </div>
      ) : (
        <div className="flex flex-col items-start gap-3">
          <FormError message={issue.isError ? getErrorMessage(issue.error) : null} />
          <Button type="button" onClick={request} disabled={issue.isPending} className="h-11 sm:h-9">
            {issue.isPending ? COPY.issuing : COPY.issue}
          </Button>
        </div>
      )}
    </section>
  );
}
