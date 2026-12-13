"use client";

import { BookOpen } from "lucide-react";
import { redirect } from "next/navigation";
import { useState } from "react";

import { CameraPreview } from "@/components/assessment/cameraPreview";
import { ChallengeSkeleton } from "@/components/assessment/challengeSkeleton";
import { ChallengeTimer } from "@/components/assessment/challengeTimer";
import { ChallengeWorkspace } from "@/components/assessment/challengeWorkspace";
import { DocumentationPanel } from "@/components/assessment/documentationPanel";
import { ExamIntegrityGate } from "@/components/assessment/examIntegrityGate";
import { AppHeader } from "@/components/header/appHeader";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { useChallenge } from "@/hooks/useChallenge";
import { useChallengeTelemetry } from "@/hooks/useChallengeTelemetry";
import { useExamIntegrity } from "@/hooks/useExamIntegrity";
import { cn } from "@/lib/utils";

type ChallengePageClientProps = { sessionId: string };

export function ChallengePageClient({ sessionId }: ChallengePageClientProps) {
  const challenge = useChallenge(sessionId);
  // Once opened, the panel stays mounted when closed so the iframe keeps its page and never reloads (BR-005).
  const [docsState, setDocsState] = useState<"closed" | "open" | "hidden">("closed");
  const open = challenge.data?.status === "open";
  const integrity = useExamIntegrity(open);
  const telemetry = useChallengeTelemetry();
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

  const { data } = challenge;
  // No longer open: where the assessment went next, as FastAPI stored it.
  if (data.status === "submitted") redirect(`${ROUTES.ASSESSMENT}/${sessionId}/interview`);
  if (data.status === "ended") redirect(`${ROUTES.RESULTS}/${sessionId}`);

  // FastAPI is still writing the challenge: nothing to solve yet, and nothing the screen can speed up.
  if (data.status === "generating") {
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="text-sm">O desafio ainda está sendo preparado.</p>
          <Button variant="outline" onClick={() => challenge.refetch()} className="h-11 sm:h-9">
            Verificar de novo
          </Button>
        </main>
      </>
    );
  }

  const docsOpen = docsState === "open";
  const docsMounted = docsState !== "closed";
  const toggleDocs = () => setDocsState((current) => (current === "open" ? "hidden" : "open"));

  return (
    <div className="flex flex-1 flex-col lg:h-dvh lg:max-h-dvh">
      <ExamIntegrityGate
        stage="challenge"
        blocked={integrity.blocked}
        reason={integrity.reason}
        fullscreenSupported={integrity.fullscreenSupported}
        pending={integrity.pending}
        error={integrity.error}
        deadline={data.deadline}
        onEnter={integrity.enter}
      >
        <div className={cn(docsOpen && "max-lg:invisible")}>
          <AppHeader>
            <div className="flex min-w-0 items-center gap-2 sm:gap-4">
              <p className="hidden truncate text-sm text-muted-foreground sm:block">
                {TRACK_LABELS[data.track]} · Desafio
              </p>
              <ChallengeTimer deadline={data.deadline} />
            </div>
          </AppHeader>
        </div>
        <main className="flex min-w-0 flex-1 flex-col lg:min-h-0 lg:flex-row">
          <div className={cn("flex min-w-0 flex-1 flex-col lg:min-h-0", docsOpen && "max-lg:invisible")}>
            <ChallengeWorkspace
              challenge={data}
              onEditorPaste={telemetry.recordPaste}
              getTelemetry={() => telemetry.snapshot(integrity.getTabSwitches())}
              toolbarAction={
                <div className="flex items-center gap-2">
                  <CameraPreview stream={integrity.cameraStream} />
                  <Button
                    type="button"
                    variant={docsOpen ? "secondary" : "outline"}
                    size="sm"
                    aria-expanded={docsOpen}
                    onClick={toggleDocs}
                    className="h-11 gap-1.5 px-3 sm:h-9"
                  >
                    <BookOpen aria-hidden className="size-4" />
                    Documentação
                  </Button>
                </div>
              }
            />
          </div>
          {docsMounted && (
            <DocumentationPanel track={data.track} open={docsOpen} onClose={() => setDocsState("hidden")} />
          )}
        </main>
      </ExamIntegrityGate>
    </div>
  );
}
