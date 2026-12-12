import type { Metadata } from "next";
import { Suspense } from "react";

import { ChallengeSkeleton } from "@/components/assessment/challengeSkeleton";
import { AppHeader } from "@/components/header/appHeader";

import { ChallengePageClient } from "./challengePageClient";

export const metadata: Metadata = { title: "Desafio" };

/** The id is known only per request (Cache Components): the skeleton is the prerendered shell. */
export default function ChallengePage({ params }: PageProps<"/assessment/[sessionId]">) {
  return (
    <Suspense
      fallback={
        <>
          <AppHeader />
          <ChallengeSkeleton />
        </>
      }
    >
      {params.then(({ sessionId }) => (
        <ChallengePageClient sessionId={sessionId} />
      ))}
    </Suspense>
  );
}