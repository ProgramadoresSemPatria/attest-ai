"use client";

import { redirect } from "next/navigation";

import { AppHeader } from "@/components/header/appHeader";
import { CertificatePanel } from "@/components/results/certificatePanel";
import { ResultsSkeleton } from "@/components/results/resultsSkeleton";
import { ResultsView } from "@/components/results/resultsView";
import { Button } from "@/components/ui/button";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import { ROUTES } from "@/constants/routes";
import { useAssessmentResults } from "@/hooks/useAssessmentResults";
import { httpStatus } from "@/utils/assessmentResults";

type ResultsPageClientProps = { sessionId: string; origin: string | null };

export function ResultsPageClient({ sessionId, origin }: ResultsPageClientProps) {
  const { results, report, feedback, retryReport, retryFeedback, reload } = useAssessmentResults(sessionId);
  const status = results.error ? httpStatus(results.error) : null;

  // No session: same as the other logged-in pages.
  if (status === 401) redirect(ROUTES.LOGIN);

  const header = (
    <div data-results-report>
      <AppHeader />
    </div>
  );

  if (results.isPending) {
    return (
      <>
        {header}
        <ResultsSkeleton />
      </>
    );
  }

  if (results.isError || !report || !feedback) {
    // 400 is an id that is not a UUID: to the candidate, an assessment that does not exist, like a 404.
    const notFound = status === 400 || status === 404;
    return (
      <>
        {header}
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <h1 className="text-sm font-normal">{notFound ? COPY.notFound : COPY.unavailable}</h1>
          {notFound ? null : (
            <Button variant="outline" onClick={() => void results.refetch()} className="h-11 sm:h-9">
              {COPY.retry}
            </Button>
          )}
        </main>
      </>
    );
  }

  return (
    <>
      {header}
      <ResultsView
        results={results.data}
        report={report}
        feedback={feedback}
        onRetryReport={retryReport}
        onRetryFeedback={retryFeedback}
        onReload={reload}
        certificate={<CertificatePanel assessmentId={results.data.assessmentId} origin={origin} />}
      />
    </>
  );
}
