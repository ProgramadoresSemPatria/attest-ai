import type { Metadata } from "next";
import { Suspense } from "react";

import { InterviewSkeleton } from "@/components/assessment/interviewSkeleton";
import { AppHeader } from "@/components/header/appHeader";

import { InterviewPageClient } from "./interviewPageClient";

export const metadata: Metadata = { title: "Entrevista" };

/** The id is known only per request (Cache Components): the skeleton is the prerendered shell. */
export default function InterviewPage({ params }: PageProps<"/assessment/[sessionId]/interview">) {
  return (
    <Suspense
      fallback={
        <>
          <AppHeader />
          <InterviewSkeleton />
        </>
      }
    >
      {params.then(({ sessionId }) => (
        <InterviewPageClient sessionId={sessionId} />
      ))}
    </Suspense>
  );
}
