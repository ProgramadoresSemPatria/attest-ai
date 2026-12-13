"use client";

import { Camera, Loader2, Maximize2, ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";

import { ChallengeTimer } from "@/components/assessment/challengeTimer";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { ExamBlockReason } from "@/hooks/useExamIntegrity";
import { cn } from "@/lib/utils";

type ExamIntegrityGateProps = {
  /** Which phase of the assessment is guarded: determines the copy shown in the overlay. */
  stage: "challenge" | "interview";
  /** Whether the opaque blocking overlay is covering the assessment right now. */
  blocked: boolean;
  reason: ExamBlockReason;
  fullscreenSupported: boolean;
  pending: boolean;
  error: string | null;
  /** On the challenge screen, keeps the running server timer visible even while covered. */
  deadline?: string | null;
  onEnter: () => void;
  children: ReactNode;
};

function blockHeading(reason: ExamBlockReason): string {
  switch (reason) {
    case "initial":
      return "Pronto para entrar na prova?";
    case "camera":
      return "A câmera foi desligada";
    case "fullscreen":
      return "Você saiu da tela cheia";
    case "focus":
      return "Você saiu da aba ou janela da prova";
    case null:
      return "";
  }
}

function blockDescription(reason: ExamBlockReason, stage: "challenge" | "interview", fullscreenSupported: boolean): string {
  if (reason === "initial") {
    const mode = fullscreenSupported
      ? "Ao clicar abaixo, ativaremos a câmera (somente vídeo, sem áudio) e a tela cheia."
      : "Ao clicar abaixo, ativaremos a câmera (somente vídeo, sem áudio).";
    const privacy = "A imagem da câmera fica só no seu navegador como miniatura e nunca é gravada, fotografada, enviada ou guardada.";
    return `${mode} ${privacy}`;
  }
  const saved =
    stage === "challenge"
      ? "O tempo continua correndo e seu código continua salvo."
      : "Sua resposta continua salva.";
  if (reason === "camera") {
    return `Ative a câmera novamente para continuar. ${saved}`;
  }
  if (reason === "fullscreen") {
    return `Volte para a tela cheia para continuar vendo a prova. ${saved}`;
  }
  return `Essa saída foi registrada na telemetria (ela não reprova sozinha). ${saved}`;
}

/**
 * Covers the challenge or interview with an opaque dialog until camera and (when supported) fullscreen
 * are active, and whenever the candidate leaves fullscreen, turns off the camera or switches tabs (BR-021).
 *
 * The guarded content stays mounted inside an `inert`, `aria-hidden`, `invisible` container so editor code,
 * answers and timers are preserved while nothing behind the overlay is readable or reachable by keyboard.
 */
export function ExamIntegrityGate({
  stage,
  blocked,
  reason,
  fullscreenSupported,
  pending,
  error,
  deadline = null,
  onEnter,
  children,
}: ExamIntegrityGateProps) {
  const initial = reason === "initial";
  const actionLabel = initial ? "Entrar na prova" : "Voltar para a prova";

  return (
    <>
      {blocked && reason !== null && (
        <dialog
          open
          aria-modal="true"
          aria-labelledby="exam-integrity-title"
          className="fixed inset-0 z-50 m-0 flex size-full max-h-none max-w-none flex-col items-center justify-center overflow-y-auto border-0 bg-background px-4 py-8 text-foreground"
        >
          <div className="flex w-full max-w-md flex-col gap-6 rounded-xl border border-border bg-card p-6 text-card-foreground shadow-sm">
            <div className="flex flex-col gap-3">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex size-10 items-center justify-center rounded-lg border border-border bg-muted text-foreground">
                  {initial ? (
                    <Camera aria-hidden className="size-5" />
                  ) : reason === "fullscreen" ? (
                    <Maximize2 aria-hidden className="size-5" />
                  ) : (
                    <ShieldAlert aria-hidden className="size-5" />
                  )}
                </span>
                {stage === "challenge" && deadline !== null && <ChallengeTimer deadline={deadline} />}
              </div>
              <h1 id="exam-integrity-title" className="text-xl font-semibold tracking-tight text-balance">
                {blockHeading(reason)}
              </h1>
              <p className="text-sm leading-relaxed text-pretty text-muted-foreground">
                {blockDescription(reason, stage, fullscreenSupported)}
              </p>
              {initial && (
                <p className="text-xs leading-relaxed text-pretty text-muted-foreground">
                  Sem assistentes de IA, sem busca na web e sem outras abas. Durante o desafio, use apenas a documentação
                  aberta dentro da prova.
                </p>
              )}
            </div>

            {error && (
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <Button
              type="button"
              disabled={pending}
              aria-busy={pending || undefined}
              onClick={() => void onEnter()}
              className="h-11 w-full"
            >
              {pending && <Loader2 aria-hidden className="animate-spin" />}
              {actionLabel}
            </Button>
          </div>
        </dialog>
      )}
      <div
        data-exam-content=""
        inert={blocked || undefined}
        aria-hidden={blocked || undefined}
        className={cn("flex min-h-0 flex-1 flex-col", blocked && "invisible select-none")}
      >
        {children}
      </div>
    </>
  );
}
