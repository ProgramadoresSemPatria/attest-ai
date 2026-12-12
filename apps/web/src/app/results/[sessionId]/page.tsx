import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { AppHeader } from "@/components/header/appHeader";
import { ResultsSkeleton } from "@/components/results/resultsSkeleton";
import { publicOrigin } from "@/server/utils/publicOrigin";

import { ResultsPageClient } from "./resultsPageClient";

// The candidate's own report and feedback: private, never indexed (BR-015).
export const metadata: Metadata = { title: "Relatório", robots: { index: false, follow: false } };

/**
 * The results page: the logged-in candidate's report, private feedback and, once FastAPI stored the
 * assessment as passed, the certificate block. Rendered per request: the certificate's QR Code needs
 * `PUBLIC_ORIGIN` read now, not frozen at build time, and the id is known only per request.
 */
export default function ResultsPage({ params }: PageProps<"/results/[sessionId]">) {
  return (
    <Suspense
      fallback={
        <>
          <AppHeader />
          <ResultsSkeleton />
        </>
      }
    >
      <Results params={params} />
    </Suspense>
  );
}

async function Results({ params }: Pick<PageProps<"/results/[sessionId]">, "params">) {
  await connection();
  const { sessionId } = await params;
  // The configured origin only, never the request's host; null renders the results without a sheet.
  return <ResultsPageClient sessionId={sessionId} origin={publicOrigin()} />;
}
