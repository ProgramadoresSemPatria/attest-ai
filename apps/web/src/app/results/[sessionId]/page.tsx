import type { Metadata } from "next";
import { Suspense } from "react";

import { ReportSkeleton } from "@/components/assessment/reportSkeleton";
import { AppHeader } from "@/components/header/appHeader";

import { ResultsPageClient } from "./resultsPageClient";

export const metadata: Metadata = { title: "Relatório" };

/** The id is known only per request (Cache Components): the skeleton is the prerendered shell. */
export default function ResultsPage({ params }: PageProps<"/results/[sessionId]">) {
  return (
    <Suspense
      fallback={
        <>
          <AppHeader />
          <ReportSkeleton />
        </>
      }
    >
      {params.then(({ sessionId }) => (
        <ResultsPageClient sessionId={sessionId} />
      ))}
    </Suspense>
  );
}
