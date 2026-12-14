"use client";

import { Camera, Check, Clock, Loader2 } from "lucide-react";
import Link from "next/link";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_CHALLENGE_KIND, TRACK_LABELS } from "@/constants/tracks";
import type { CameraCheckStatus } from "@/hooks/useCameraCheck";
import { cn } from "@/lib/utils";
import type { Track } from "@/schemas/assessment";
import type { TrackAvailability, WaitDays } from "@/schemas/dashboard";
import { formatOpensOn } from "@/utils/dashboard";
import { formatOpensAt, type StartFailure } from "@/utils/startAssessment";
import { waitRules } from "@/utils/waitDays";

/** What the last "Gerar desafio" answered, besides success (which leaves the page). */
export type StartNotice =
  | { kind: "in_progress"; assessmentId: string }
  | { kind: "waiting_period"; track: Track; opensAt: string }
  | { kind: "failed"; failure: StartFailure };

export type NewAssessmentViewProps = {
  step: 1 | 2;
  /** Each track and whether the candidate can start it now, as the server says; never decided here. */
  tracks: TrackAvailability[];
  /** BR-014's waits, as the server is configured; shown before starting, never applied here. */
  waitDays: WaitDays;
  track: Track | null;
  generating: boolean;
  notice: StartNotice | null;
  /** Video-only camera access check required before generating the challenge (BR-021). */
  camera?: { status: CameraCheckStatus; onRetry: () => void };
  onSelectTrack: (track: Track) => void;
  onContinue: () => void;
  onBack: () => void;
  onGenerate: () => void;
};

const STEP_TITLES = ["Escolha a trilha", "Antes de começar"] as const;

/** `/assessment/new`: pick a track (BR-001), read the rules (BR-005), then generate the challenge. */
export function NewAssessmentView(props: NewAssessmentViewProps) {
  const { step, track } = props;
  return (
    <main className="mx-auto grid w-full max-w-240 flex-1 gap-8 px-4 py-10 sm:py-16 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-16">
      <nav aria-label="Etapas">
        <ol className="flex gap-6 lg:flex-col lg:gap-0">
          {STEP_TITLES.map((title, index) => {
            const number = (index + 1) as 1 | 2;
            const state = number < step ? "done" : number === step ? "current" : "upcoming";
            const detail = state === "current" ? `Passo ${number} de 2` : state === "done" && track ? TRACK_LABELS[track] : null;
            return (
              <li
                key={title}
                aria-current={state === "current" ? "step" : undefined}
                className="relative flex gap-3 lg:pb-8 lg:last:pb-0"
              >
                {index < STEP_TITLES.length - 1 && (
                  <span aria-hidden="true" className="absolute top-7 bottom-0 left-3 hidden w-px bg-border lg:block" />
                )}
                <span
                  aria-hidden="true"
                  className={cn(
                    "flex size-6 shrink-0 items-center justify-center rounded-full border font-mono text-xs",
                    state === "done" && "border-foreground bg-foreground text-background",
                    state === "current" && "border-link text-link",
                    state === "upcoming" && "border-input text-muted-foreground",
                  )}
                >
                  {state === "done" ? <Check className="size-3.5" /> : number}
                </span>
                <span className="flex flex-col">
                  <span className={cn("text-sm font-medium", state === "upcoming" && "text-muted-foreground")}>
                    {title}
                  </span>
                  {detail && <span className="text-xs text-muted-foreground">{detail}</span>}
                </span>
              </li>
            );
          })}
        </ol>
      </nav>
      {step === 1 ? <TrackStep {...props} /> : <BeforeStartStep {...props} />}
    </main>
  );
}

/** Why a track cannot be picked now, as the server said, or null when it can. */
function closedReason(track: TrackAvailability): string | null {
  switch (track.availability) {
    case "open":
      return null;
    case "unavailable":
      return "Em breve";
    case "in_progress":
      return "Avaliação em andamento";
    case "waiting":
      return `Reabre em ${formatOpensOn(track.opensAt)}`;
  }
}

function TrackStep({ tracks, waitDays, track, onSelectTrack, onContinue }: NewAssessmentViewProps) {
  const rules = waitRules(waitDays);
  return (
    <section aria-labelledby="step-title" className="flex flex-col gap-6">
      <header className="flex flex-col gap-1.5">
        <h1 id="step-title" className="text-3xl font-bold tracking-tight">
          Escolha a trilha
        </h1>
        <p className="text-sm text-muted-foreground">Cada avaliação certifica uma trilha.</p>
      </header>
      {rules.length > 0 && (
        <Alert role="note">
          <Clock aria-hidden />
          <AlertTitle>Prazo para fazer outra avaliação</AlertTitle>
          <AlertDescription>{rules.join(" ")}</AlertDescription>
        </Alert>
      )}
      <fieldset className="flex flex-col gap-3">
        <legend className="sr-only">Trilha</legend>
        {tracks.map((option) => {
          const reason = closedReason(option);
          const open = reason === null;
          const checked = track === option.track;
          return (
            <label
              key={option.track}
              className={cn(
                "flex items-center gap-4 rounded-xl border p-5 transition-colors",
                open ? "cursor-pointer border-input bg-card hover:border-link/60" : "cursor-not-allowed border-dashed border-border",
                checked && "border-link ring-1 ring-link",
                "has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring",
              )}
            >
              <input
                type="radio"
                name="track"
                value={option.track}
                checked={checked}
                disabled={!open}
                onChange={() => onSelectTrack(option.track)}
                className="size-4 accent-link"
              />
              <span className="mr-auto flex flex-col gap-0.5">
                <span className={cn("text-lg font-semibold", !open && "text-muted-foreground")}>
                  {TRACK_LABELS[option.track]}
                </span>
                {open && <span className="text-sm text-muted-foreground">{TRACK_CHALLENGE_KIND[option.track]}</span>}
              </span>
              {reason && (
                <Badge
                  variant="outline"
                  className={cn("text-muted-foreground", option.availability === "waiting" && "border-warning/40 text-warning")}
                >
                  {reason}
                </Badge>
              )}
            </label>
          );
        })}
      </fieldset>
      <div className="flex justify-end">
        <Button className="h-11 px-6" disabled={track === null} onClick={onContinue}>
          Continuar
        </Button>
      </div>
    </section>
  );
}

function BeforeStartStep({ waitDays, track, generating, notice, camera, onBack, onGenerate }: NewAssessmentViewProps) {
  const cameraStatus = camera?.status ?? "granted";
  const cameraReady = cameraStatus === "granted";
  return (
    <section aria-labelledby="step-title" className="flex flex-col gap-6">
      <header className="flex flex-col gap-1.5">
        <h1 id="step-title" className="text-3xl font-bold tracking-tight">
          Antes de começar
        </h1>
        <p className="text-sm text-muted-foreground">
          O desafio é gerado só para você quando você clicar em &quot;Gerar desafio&quot;.
        </p>
      </header>
      <dl className="flex flex-col divide-y divide-border border-y border-border">
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">Tempo</dt>
          <dd className="text-pretty text-muted-foreground">
            O desafio tem um tempo definido pelo servidor, mostrado assim que ele aparece. O tempo começa quando o desafio aparece na tela, não enquanto ele é gerado, e não para se você fechar ou
            recarregar a página. Se o tempo acabar sem envio, a avaliação termina como não aprovada. A entrevista não
            conta nesse tempo.
          </dd>
        </div>
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">Como funciona</dt>
          <dd className="text-pretty text-muted-foreground">
            O desafio tem uma ou mais partes, cada uma com o seu editor. Você pode ir e voltar entre elas quantas
            vezes quiser: o código de cada parte fica guardado neste navegador enquanto você trabalha. Quando
            decidir, envia todas as partes de uma vez, e depois do envio nada pode ser alterado. Em seguida,
            responde a duas ou três perguntas sobre as decisões do seu próprio código.
          </dd>
        </div>
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">O que é permitido</dt>
          <dd className="text-pretty text-muted-foreground">
            Resolva sem assistentes de IA, sem busca na web e sem abrir outras abas. A única consulta permitida
            é a documentação que a própria prova oferecer. A entrevista vai perguntar sobre as decisões do seu
            código.
          </dd>
        </div>
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">Câmera e tela cheia</dt>
          <dd className="text-pretty text-muted-foreground">
            Para começar e durante a prova, pedimos acesso à câmera (somente vídeo, sem áudio) e tela cheia quando o
            navegador suportar. A imagem fica só no seu navegador como miniatura e nunca é gravada, fotografada,
            enviada ou guardada.
          </dd>
        </div>
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">Depois da avaliação</dt>
          <dd className="text-pretty text-muted-foreground">
            {waitRules(waitDays).map((rule) => (
              <span key={rule} className="block font-medium text-foreground">
                {rule}
              </span>
            ))}
            Abandonar ou deixar o tempo acabar conta como não passar. O resultado mostra o motivo.
          </dd>
        </div>
        <div className="grid gap-2 py-5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-6">
          <dt className="font-semibold">O que registramos</dt>
          <dd className="text-pretty text-muted-foreground">
            Enquanto você resolve, o navegador registra quando você cola texto no editor (e o trecho colado), quando
            sai da página do desafio e o tempo gasto, e envia junto com a solução. Isso não reprova ninguém: serve
            para a entrevista perguntar sobre o que você colou.
          </dd>
        </div>
      </dl>
      {camera && <CameraStatusBlock status={cameraStatus} onRetry={camera.onRetry} />}
      {notice && <StartNoticeAlert notice={notice} />}
      {generating && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 aria-hidden className="size-4 animate-spin" />
          Gerando seu desafio. Isso leva alguns segundos.
        </p>
      )}
      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <Button variant="outline" className="h-11 px-6" disabled={generating} onClick={onBack}>
          Voltar
        </Button>
        <Button
          className="h-11 px-6"
          disabled={generating || track === null || !cameraReady}
          aria-busy={generating || undefined}
          onClick={onGenerate}
        >
          {generating && <Loader2 aria-hidden className="animate-spin" />}
          {generating ? "Gerando…" : "Gerar desafio"}
        </Button>
      </div>
    </section>
  );
}

function CameraStatusBlock({ status, onRetry }: { status: CameraCheckStatus; onRetry: () => void }) {
  if (status === "checking") {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 aria-hidden className="size-4 animate-spin" />
        Verificando acesso à câmera (somente vídeo, sem áudio)…
      </p>
    );
  }
  if (status === "granted") {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-success">
        <Camera aria-hidden className="size-4 shrink-0" />
        Câmera liberada. A imagem fica só no seu navegador e nunca é gravada nem enviada.
      </p>
    );
  }
  const title =
    status === "unavailable"
      ? "Nenhuma câmera disponível foi encontrada."
      : "É preciso liberar a câmera para gerar o desafio.";
  const description =
    status === "unavailable"
      ? "Conecte ou ative uma câmera (somente vídeo, sem áudio) e tente de novo. A imagem não é gravada nem enviada."
      : "Permita o acesso à câmera (somente vídeo, sem áudio) nas permissões do navegador e tente de novo. A imagem fica só no seu navegador.";
  return (
    <Alert variant="destructive">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-3">
        <span>{description}</span>
        <Button type="button" variant="outline" onClick={onRetry} className="h-11 px-4 sm:h-9">
          Tentar de novo
        </Button>
      </AlertDescription>
    </Alert>
  );
}

function StartNoticeAlert({ notice }: { notice: StartNotice }) {
  switch (notice.kind) {
    case "in_progress":
      return (
        <Alert>
          <AlertTitle>Você já tem uma avaliação em andamento.</AlertTitle>
          <AlertDescription className="flex flex-col items-start gap-3">
            Termine ou abandone essa avaliação antes de começar outra.
            <Link
              href={`${ROUTES.ASSESSMENT}/${notice.assessmentId}`}
              className={cn(buttonVariants(), "h-11 px-5 sm:h-9")}
            >
              Retomar
            </Link>
          </AlertDescription>
        </Alert>
      );
    case "waiting_period":
      return (
        <Alert>
          <AlertTitle>
            Uma nova avaliação de {TRACK_LABELS[notice.track]} abre em {formatOpensAt(notice.opensAt)}.
          </AlertTitle>
          <AlertDescription>Nada foi iniciado. Esse é o período de espera depois da última avaliação.</AlertDescription>
        </Alert>
      );
    case "failed":
      return (
        <Alert variant="destructive">
          <AlertTitle>{notice.failure.title}</AlertTitle>
          <AlertDescription>{notice.failure.body}</AlertDescription>
        </Alert>
      );
  }
}
