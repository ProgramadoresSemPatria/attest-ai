"use client";

import { redirect, useRouter } from "next/navigation";
import { useState } from "react";

import { NewAssessmentView, type StartNotice } from "@/components/assessment/newAssessmentView";
import { AppHeader } from "@/components/header/appHeader";
import { ROUTES } from "@/constants/routes";
import { Button } from "@/components/ui/button";
import { useAssessmentOverview } from "@/hooks/useAssessmentOverview";
import { useCameraCheck } from "@/hooks/useCameraCheck";
import { useSession } from "@/hooks/useSession";
import { useStartAssessment } from "@/hooks/useStartAssessment";
import type { Track } from "@/schemas/assessment";
import type { TrackAvailability } from "@/schemas/dashboard";
import { httpStatus } from "@/utils/assessmentResults";
import { describeStartFailure } from "@/utils/startAssessment";

/** With a single open track it is chosen for the candidate, who still confirms it with "Continuar". */
function preselected(tracks: TrackAvailability[]): Track | null {
  const open = tracks.filter((track) => track.availability === "open");
  return open.length === 1 ? (open[0]?.track ?? null) : null;
}

export function NewAssessmentPageClient() {
  const { data: account } = useSession();
  const router = useRouter();
  const start = useStartAssessment();
  // Each track's availability, as FastAPI's start rule reads it; the start still decides.
  const overview = useAssessmentOverview();
  const [step, setStep] = useState<1 | 2>(1);
  const [chosen, setChosen] = useState<Track | null>(null);
  const [notice, setNotice] = useState<StartNotice | null>(null);
  const camera = useCameraCheck(step === 2);

  // No session, or it ended while starting: log in again.
  if (account === null || httpStatus(start.error) === 401) redirect(ROUTES.LOGIN);

  if (!overview.data) {
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          {overview.isError ? (
            <>
              <p className="text-sm">Não foi possível carregar as trilhas. Tente de novo em alguns minutos.</p>
              <Button variant="outline" onClick={() => overview.refetch()} className="h-11 sm:h-9">
                Tentar de novo
              </Button>
            </>
          ) : (
            <p role="status" className="text-sm text-muted-foreground">
              Carregando…
            </p>
          )}
        </main>
      </>
    );
  }

  const tracks = overview.data.tracks;
  const track = chosen ?? preselected(tracks);

  // After "started" the page is already on its way to the challenge: keep the button pending.
  const generating = start.isPending || start.data?.status === "started";

  function generate() {
    if (track === null || camera.status !== "granted") return;
    setNotice(null);
    start.mutate(
      { track },
      {
        onSuccess: (outcome) => {
          if (outcome.status === "started") router.push(`${ROUTES.ASSESSMENT}/${outcome.assessmentId}`);
          else if (outcome.status === "in_progress") setNotice({ kind: "in_progress", assessmentId: outcome.assessmentId });
          else setNotice({ kind: "waiting_period", track, opensAt: outcome.opensAt });
        },
        onError: (error) => setNotice({ kind: "failed", failure: describeStartFailure(error) }),
      },
    );
  }

  return (
    <>
      <AppHeader />
      <NewAssessmentView
        step={step}
        tracks={tracks}
        waitDays={overview.data.waitDays}
        track={track}
        generating={generating}
        notice={notice}
        camera={{ status: camera.status, onRetry: camera.retry }}
        onSelectTrack={setChosen}
        onContinue={() => setStep(2)}
        onBack={() => {
          setNotice(null);
          setStep(1);
        }}
        onGenerate={generate}
      />
    </>
  );
}
