"use client";

import { Loader2 } from "lucide-react";
import { redirect, useRouter } from "next/navigation";
import { useState } from "react";

import { BeforeStartNotice } from "@/components/assessment/beforeStartNotice";
import { TrackPicker } from "@/components/assessment/trackPicker";
import { AppHeader } from "@/components/header/appHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { useSession } from "@/hooks/useSession";
import { useStartAssessment } from "@/hooks/useStartAssessment";
import type { Track } from "@/schemas/assessment";
import { getErrorMessage } from "@/utils/errorMessage";

const AI_UNAVAILABLE = "Não conseguimos gerar o desafio agora. Nada foi iniciado. Tente de novo em alguns minutos.";

/** What went wrong, in words the candidate can act on. Nothing was started in any of these cases. */
function startErrorMessage(error: ReturnType<typeof useStartAssessment>["error"]) {
  const status = error?.data?.httpStatus;
  if (status === 429) return "Você iniciou muitas avaliações na última hora. Tente de novo mais tarde.";
  if (status === 502 || status === 503 || status === 504) return AI_UNAVAILABLE;
  // A closed track, an assessment in progress or the waiting period: the API's code has its own message.
  return getErrorMessage(error);
}

/** Two steps: pick the track (BR-001), then read the rules and generate the challenge. */
export function NewAssessmentPageClient() {
  const session = useSession();
  const [step, setStep] = useState<"track" | "rules">("track");
  const [track, setTrack] = useState<Track | null>(null);
  const router = useRouter();
  const starting = useStartAssessment();

  // No session: same as the other logged-in pages.
  if (session.data === null || starting.error?.data?.httpStatus === 401) redirect(ROUTES.LOGIN);

  // Still "generating" while the challenge page opens, so the button cannot start a second one.
  const generating = starting.isPending || starting.isSuccess;

  function handleGenerate() {
    if (track === null) return;
    starting.mutate(
      { track },
      { onSuccess: ({ sessionId }) => router.push(`${ROUTES.ASSESSMENT}/${sessionId}`) },
    );
  }

  function handleBack() {
    starting.reset();
    setStep("track");
  }

  return (
    <>
      <AppHeader>
        <p className="text-sm text-muted-foreground">Nova avaliação</p>
      </AppHeader>
      <main className="mx-auto flex w-full max-w-xl flex-col gap-6 px-4 py-8">
        {step === "track" || track === null ? (
          <>
            <div className="flex flex-col gap-1">
              <p className="text-sm text-muted-foreground">Passo 1 de 2</p>
              <h1 className="text-lg font-medium">Escolha a trilha</h1>
            </div>
            <TrackPicker value={track} onChange={setTrack} />
            <div className="flex justify-end">
              <Button disabled={track === null} onClick={() => setStep("rules")} className="h-11 sm:h-9">
                Continuar
              </Button>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-col gap-1">
              <p className="text-sm text-muted-foreground">Passo 2 de 2 · {TRACK_LABELS[track]}</p>
              <h1 className="text-lg font-medium">Antes de começar</h1>
            </div>
            <BeforeStartNotice />
            {starting.isError && (
              <Alert variant="destructive">
                <AlertDescription>{startErrorMessage(starting.error)}</AlertDescription>
              </Alert>
            )}
            {generating && (
              <p role="status" className="text-sm text-muted-foreground">
                Gerando seu desafio. Isso leva alguns segundos.
              </p>
            )}
            <div className="flex justify-end gap-3">
              <Button variant="outline" disabled={generating} onClick={handleBack} className="h-11 sm:h-9">
                Voltar
              </Button>
              <Button disabled={generating} aria-busy={generating} onClick={handleGenerate} className="h-11 sm:h-9">
                {generating && <Loader2 aria-hidden className="animate-spin" />}
                Gerar desafio
              </Button>
            </div>
          </>
        )}
      </main>
    </>
  );
}
