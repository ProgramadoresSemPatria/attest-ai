import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { AppHeader } from "@/components/header/appHeader";
import { SavedCertificate } from "@/components/results/certificatePanel";
import { ReportSkeleton } from "@/components/results/reportSkeleton";
import { publicOrigin } from "@/server/utils/publicOrigin";

import { ResultsPageClient } from "./resultsPageClient";

// The candidate's own report and feedback: private, never indexed (BR-015).
export const metadata: Metadata = { title: "Relatório", robots: { index: false, follow: false } };

/**
 * The results page: the logged-in candidate's report, private feedback and, once FastAPI stored the
 * assessment as passed, the certificate block. Rendered per request: the certificate's QR Code needs
 * `PUBLIC_ORIGIN` read now, not frozen at build time, and the id is known only per request.
 */
export default function ResultsPage({ params, searchParams }: PageProps<"/results/[sessionId]">) {
  return (
    <Suspense
      fallback={
        <>
          <AppHeader />
          <ReportSkeleton />
        </>
      }
    >
      <Results params={params} searchParams={searchParams} />
    </Suspense>
  );
}

async function Results({ params, searchParams }: PageProps<"/results/[sessionId]">) {
  await connection();
  const { sessionId } = await params;
  if ((await searchParams).certificate === "1") {
    return (
      <>
        <div data-results-report><AppHeader /></div>
        <main className="px-4 py-8">
          <h1 className="sr-only" data-results-report>Meu certificado</h1>
          <SavedCertificate assessmentId={sessionId} origin={publicOrigin()} />
        </main>
      </>
    );
  }
  // The configured origin only, never the request's host; null renders the results without a sheet.
  return <ResultsPageClient sessionId={sessionId} origin={publicOrigin()} />;
}
