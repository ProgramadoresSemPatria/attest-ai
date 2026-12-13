"use client";

import { redirect } from "next/navigation";

import { ChallengeSkeleton } from "@/components/assessment/challengeSkeleton";
import { ChallengeWorkspace } from "@/components/assessment/challengeWorkspace";
import { AppHeader } from "@/components/header/appHeader";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { useChallenge } from "@/hooks/useChallenge";

type ChallengePageClientProps = { sessionId: string };

export function ChallengePageClient({ sessionId }: ChallengePageClientProps) {
  const challenge = useChallenge(sessionId);
  const status = challenge.error?.data?.httpStatus;

  // No session: same as the home page.
  if (status === 401) redirect(ROUTES.LOGIN);

  if (challenge.isPending) {
    return (
      <>
        <AppHeader />
        <ChallengeSkeleton />
      </>
    );
  }

  if (challenge.isError) {
    // 400 is an id that is not a UUID: to the candidate, it is just an assessment that does not exist.
    const notFound = status === 400 || status === 404;
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="text-sm">
            {notFound
              ? "Avaliação não encontrada."
              : "Não foi possível carregar o desafio. Tente de novo em alguns minutos."}
          </p>
          {!notFound && (
            <Button variant="outline" onClick={() => challenge.refetch()} className="h-11 sm:h-9">
              Tentar de novo
            </Button>
          )}
        </main>
      </>
    );
  }

  const { track, status: assessmentStatus } = challenge.data;
  // Already submitted (a reload, the back button): the challenge cannot change any more (BR-020).
  if (assessmentStatus === "interviewing") redirect(`${ROUTES.ASSESSMENT}/${sessionId}/interview`);

  return (
    <div className="flex flex-1 flex-col lg:h-dvh lg:max-h-dvh">
      <AppHeader>
        <p className="text-sm text-muted-foreground">{TRACK_LABELS[track]} · Desafio</p>
      </AppHeader>
      <ChallengeWorkspace challenge={challenge.data} />
    </div>
  );
}
