"use client";

import { CandidateNameForm } from "@/components/account/candidateNameForm";
import { useIssueCertificate } from "@/hooks/useIssueCertificate";
import { getErrorMessage } from "@/utils/errorMessage";

// TEST-ONLY page, served only by the opt-in end-to-end build (`ATTEST_E2E_PAGES=1`, see next.config.ts): the
// real name form and the real issue hook, for `tests/candidateName.e2e.test.ts`. Not a product screen: where
// the name form lives is still a product decision.
const ASSESSMENT_ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";

export default function CandidateNameE2EPage() {
  const issue = useIssueCertificate();
  let state = "idle";
  if (issue.data) state = `outcome:${issue.data.status}`;
  else if (issue.error) {
    state = `error:${issue.error.data?.code ?? ""}:${issue.error.data?.apiCode ?? ""}:${getErrorMessage(issue.error)}`;
  } else if (issue.isPending) state = "pending";

  return (
    <main className="mx-auto flex max-w-md flex-col gap-6 p-8">
      <CandidateNameForm />
      <button id="issue" type="button" onClick={() => issue.mutate({ assessmentId: ASSESSMENT_ID })}>
        Pedir certificado
      </button>
      <output id="issue-state">{state}</output>
    </main>
  );
}
