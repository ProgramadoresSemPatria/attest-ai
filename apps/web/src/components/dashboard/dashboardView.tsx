"use client";

import { Ban, Check, CircleAlert, CircleCheck, CircleX, Clock, Copy, Info } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { CertificateQrCodeView } from "@/components/certificate/certificateQrCodeView";
import { AbandonAssessmentDialog } from "@/components/dashboard/abandonAssessmentDialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { cn } from "@/lib/utils";
import type {
  DashboardCertificate,
  DashboardCertificateList,
  DashboardCurrentAssessment,
  DashboardEndedStatus,
  DashboardHistoryEntry,
  DashboardOverview,
  DashboardSection,
  TrackAvailability,
  WaitDays,
} from "@/schemas/dashboard";
import { formatStartDate } from "@/utils/assessmentResults";
import { certificateVerificationUrl } from "@/utils/certificateVerification";
import { formatIssueDate } from "@/utils/certificateSummary";
import { useTimeLeft } from "@/hooks/useTimeLeft";
import {
  DASHBOARD_STAGES,
  doneStages,
  ENDED_STATUS_LABELS,
  formatOpensOn,
  formatTimeLeft,
  OPEN_STATUS_NOTES,
  resumePath,
} from "@/utils/dashboard";

export type DashboardViewProps = {
  /** "Olá, Ana", or "Seu painel" without a stored name. */
  heading: string;
  assessments: DashboardSection<DashboardOverview>;
  certificates: DashboardSection<DashboardCertificateList>;
  /** The server's answer on which tracks the candidate can start now; only shown, never decided here. */
  tracks: DashboardSection<TrackAvailability[]>;
  /** `PUBLIC_ORIGIN`, read by the server page; null shows certificates without link or QR Code. */
  origin: string | null;
  /** `ended`: FastAPI answered that the assessment had already ended (409), so nothing was abandoned. */
  abandon: { pending: boolean; failed: boolean; ended: boolean; onConfirm: (assessmentId: string) => void };
  onCopyLink: (url: string) => void;
};

/**
 * The logged-in candidate's dashboard. Renders only what its props carry: a section with no source yet is
 * shown as unavailable, never as an empty list, and nothing here decides eligibility (FastAPI answers the
 * start).
 */
export function DashboardView({
  heading,
  assessments,
  certificates,
  tracks,
  origin,
  abandon,
  onCopyLink,
}: DashboardViewProps) {
  const current = assessments.status === "ready" ? assessments.data.current : null;
  // The list never shows an assessment while its challenge is being written; the tracks do, as in progress.
  const preparing =
    assessments.status === "ready" &&
    current === null &&
    tracks.status === "ready" &&
    tracks.data.some((track) => track.availability === "in_progress");
  const blockedBy = current
    ? "Termine ou abandone a avaliação em andamento."
    : preparing
      ? "Aguarde o desafio ficar pronto."
      : null;

  return (
    <main className="mx-auto flex w-full max-w-232 flex-1 flex-col gap-10 px-4 py-10 sm:py-16">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <h1 className="text-3xl font-bold tracking-tight wrap-anywhere">{heading}</h1>
        <div className="flex flex-col gap-2 sm:items-end">
          <StartAction blockedBy={blockedBy} />
          {tracks.status === "ready" && <WaitingTracks tracks={tracks.data} />}
        </div>
      </div>

      {assessments.status === "ready" && assessments.data.current && (
        <CurrentAssessmentCard
          assessment={assessments.data.current}
          waitDays={assessments.data.waitDays}
          abandon={abandon}
        />
      )}
      {preparing && (
        <Alert>
          <Info aria-hidden />
          <AlertDescription>
            Seu desafio está sendo preparado. Atualize a página em instantes para abri-lo. Se a preparação falhar, você
            poderá começar de novo em alguns minutos.
          </AlertDescription>
        </Alert>
      )}

      <CertificatesSection certificates={certificates} origin={origin} onCopyLink={onCopyLink} />

      <section aria-labelledby="history-title" className="flex flex-col gap-4">
        <h2 id="history-title" className="text-xl font-semibold tracking-tight">
          Histórico
        </h2>
        <SectionBody
          section={assessments}
          unavailable="A lista das suas avaliações ainda não está disponível no painel."
          failed="Não foi possível carregar suas avaliações."
          skeleton={<Skeleton className="h-24 w-full" />}
        >
          {(overview) => <History overview={overview} certificate={certificateLookup(certificates)} />}
        </SectionBody>
      </section>
    </main>
  );
}

/** "Iniciar avaliação": off only while a known assessment is in progress (BR-014); "Retomar" is primary then. */
/** Why the candidate cannot start now, or null when the start screen may be opened (FastAPI still decides). */
function StartAction({ blockedBy }: { blockedBy: string | null }) {
  if (blockedBy !== null) {
    return (
      <>
        <Button disabled className="h-11 px-5">
          Iniciar avaliação
        </Button>
        <p className="text-sm text-muted-foreground">{blockedBy}</p>
      </>
    );
  }
  return (
    <Link href={ROUTES.NEW_ASSESSMENT} className={cn(buttonVariants(), "h-11 self-start px-5")}>
      Iniciar avaliação
    </Link>
  );
}

/** The tracks in their waiting period (BR-014, D-11), with the day the server says each reopens. */
function WaitingTracks({ tracks }: { tracks: TrackAvailability[] }) {
  const waiting = tracks.filter((track) => track.availability === "waiting");
  if (waiting.length === 0) return null;
  return (
    <ul className="flex flex-col gap-1 sm:items-end">
      {waiting.map((track) => (
        <li key={track.track}>
          <Badge className="bg-warning-muted text-warning">
            <Clock aria-hidden />
            {TRACK_LABELS[track.track]} reabre em {formatOpensOn(track.opensAt)}
          </Badge>
        </li>
      ))}
    </ul>
  );
}

/**
 * Time left on the challenge, counted to the server's deadline (main's challenge time rule). Shown only while the challenge is
 * open; at zero it says so and ends nothing: the server closes the assessment.
 */
function TimeLeft({ deadline }: { deadline: string }) {
  const msLeft = useTimeLeft(deadline);
  if (msLeft === null) return null;
  const secondsLeft = Math.floor(msLeft / 1000);
  if (secondsLeft === 0) {
    return <p className="font-mono text-sm text-muted-foreground">Tempo esgotado</p>;
  }
  const low = secondsLeft < 10 * 60;
  return (
    <p
      className={cn(
        "flex w-fit items-center gap-1.5 rounded-md px-2 py-1 font-mono text-lg tabular-nums",
        low ? "bg-warning-muted text-warning" : "bg-muted",
      )}
    >
      {low && <Clock aria-hidden className="size-4" />}
      {formatTimeLeft(secondsLeft)}
      <span className="font-sans text-xs text-muted-foreground">{low ? "menos de 10 min" : "restantes"}</span>
    </p>
  );
}

function CurrentAssessmentCard({
  assessment,
  waitDays,
  abandon,
}: {
  assessment: DashboardCurrentAssessment;
  waitDays: WaitDays;
  abandon: DashboardViewProps["abandon"];
}) {
  const done = doneStages(assessment.status);
  const trackLabel = TRACK_LABELS[assessment.track];
  return (
    <section
      aria-labelledby="current-title"
      className="flex flex-col gap-5 rounded-xl border-l-2 border-l-primary bg-card p-6 text-card-foreground"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex flex-col gap-1">
          <p className="text-sm text-muted-foreground">Avaliação em andamento</p>
          <h2 id="current-title" className="text-xl font-semibold tracking-tight">
            {trackLabel}
          </h2>
          <p className="text-sm text-muted-foreground">
            Iniciada em {formatStartDate(assessment.startedAt)}. {OPEN_STATUS_NOTES[assessment.status]}
          </p>
        </div>
        {assessment.status === "in_progress" && assessment.deadline && <TimeLeft deadline={assessment.deadline} />}
      </div>
      <ol aria-label="Etapas da avaliação" className="flex flex-wrap items-center gap-x-2 gap-y-3">
        {DASHBOARD_STAGES.map((stage, index) => {
          const state = index < done ? "done" : index === done ? "current" : "upcoming";
          return (
            <li key={stage} className="flex items-center gap-2" aria-current={state === "current" ? "step" : undefined}>
              {index > 0 && <span aria-hidden="true" className="h-px w-3 bg-border" />}
              <span
                aria-hidden="true"
                className={cn(
                  "flex size-6 items-center justify-center rounded-full border font-mono text-xs",
                  state === "done" && "border-foreground bg-foreground text-background",
                  state === "current" && "border-link text-link",
                  state === "upcoming" && "border-input text-muted-foreground",
                )}
              >
                {state === "done" ? <Check className="size-3.5" /> : index + 1}
              </span>
              <span className={cn("text-sm", state === "upcoming" ? "text-muted-foreground" : "font-medium")}>
                {stage}
                <span className="sr-only">{state === "done" ? " (concluída)" : state === "current" ? " (atual)" : ""}</span>
              </span>
            </li>
          );
        })}
      </ol>
      {abandon.ended && (
        <Alert>
          <AlertDescription>Essa avaliação já terminou: nada foi abandonado. Atualize a página.</AlertDescription>
        </Alert>
      )}
      {abandon.failed && (
        <Alert variant="destructive">
          <AlertDescription>Não foi possível abandonar a avaliação. Tente de novo em alguns minutos.</AlertDescription>
        </Alert>
      )}
      <div className="flex flex-col gap-3 sm:flex-row">
        <Link href={resumePath(assessment)} className={cn(buttonVariants(), "h-11 px-5 sm:h-9")}>
          Retomar
        </Link>
        <AbandonAssessmentDialog
          waitDays={waitDays}
          pending={abandon.pending}
          onConfirm={() => abandon.onConfirm(assessment.assessmentId)}
        />
      </div>
    </section>
  );
}

function CertificatesSection({
  certificates,
  origin,
  onCopyLink,
}: Pick<DashboardViewProps, "certificates" | "origin" | "onCopyLink">) {
  // No certificate issued: no section (the history says what happened to each assessment).
  if (certificates.status === "ready" && certificates.data.items.length === 0) return null;
  return (
    <section aria-labelledby="certificates-title" className="flex flex-col gap-4">
      <h2 id="certificates-title" className="text-xl font-semibold tracking-tight">
        Certificados
      </h2>
      <SectionBody
        section={certificates}
        unavailable="A lista dos seus certificados ainda não está disponível no painel."
        failed="Não foi possível carregar seus certificados."
        skeleton={<Skeleton className="h-40 w-full" />}
      >
        {({ items, more }) => (
          <>
            <ul className="flex flex-col gap-4">
              {items.map((certificate) => (
                <li key={certificate.certificateHash}>
                  {certificate.integrity === "valid" ? (
                    <CertificateCard certificate={certificate} origin={origin} onCopyLink={onCopyLink} />
                  ) : (
                    <InvalidCertificateCard assessmentId={certificate.assessmentId} />
                  )}
                </li>
              ))}
            </ul>
            {more && (
              <Button
                variant="outline"
                className="h-11 self-start sm:h-9"
                disabled={more.pending}
                aria-busy={more.pending || undefined}
                onClick={more.load}
              >
                {more.pending ? "Carregando…" : "Mostrar mais certificados"}
              </Button>
            )}
          </>
        )}
      </SectionBody>
    </section>
  );
}

type ValidCertificate = Extract<DashboardCertificate, { integrity: "valid" }>;

function CertificateCard({
  certificate,
  origin,
  onCopyLink,
}: { certificate: ValidCertificate } & Pick<DashboardViewProps, "origin" | "onCopyLink">) {
  const url = origin ? certificateVerificationUrl(origin, certificate.certificateHash) : null;
  const hash = certificate.certificateHash;
  const trackLabel = TRACK_LABELS[certificate.track];
  return (
    <article className="flex flex-col gap-6 rounded-xl border-l-2 border-l-success bg-card p-6 text-card-foreground sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 flex-col gap-2">
        <Badge className="bg-success-muted text-success">
          <CircleCheck aria-hidden />
          Válido
        </Badge>
        <h3 className="text-xl font-semibold tracking-tight">{trackLabel}</h3>
        <p className="text-sm text-muted-foreground">Emitido em {formatIssueDate(certificate.issuedAt)}</p>
        <Link className="w-fit py-2 text-sm underline underline-offset-4" prefetch={false}
          href={`${ROUTES.RESULTS}/${certificate.assessmentId}?certificate=1`}>
          Abrir certificado
        </Link>
        {url && (
          <>
            <a
              href={url}
              className="w-fit font-mono text-sm text-muted-foreground underline-offset-4 hover:underline"
              aria-label={`Página de verificação do certificado ${trackLabel}`}
            >
              {new URL(url).host}/verify/{hash.slice(0, 8)}…{hash.slice(-7)}
            </a>
            <div className="pt-1">
              <Button variant="outline" className="h-11 sm:h-9" onClick={() => onCopyLink(url)}>
                <Copy aria-hidden />
                Copiar link
              </Button>
            </div>
          </>
        )}
      </div>
      {url && <CertificateQrCodeView url={url} className="shrink-0 [&>figcaption]:hidden [&>svg]:size-28" />}
    </article>
  );
}

/**
 * A certificate whose stored record no longer matches its identifier. Nothing from the record is shown
 * (track and date are untrusted), and nothing to share: its verification page answers invalid.
 */
function InvalidCertificateCard({ assessmentId }: { assessmentId: string }) {
  return (
    <article className="flex flex-col gap-2 rounded-xl border-l-2 border-l-border bg-card p-6 text-card-foreground">
      <h3 className="flex items-center gap-2 text-base font-semibold">
        <CircleAlert aria-hidden className="size-4 text-muted-foreground" />
        Certificado não confirmado
      </h3>
      <p className="text-sm text-pretty text-muted-foreground">
        O registro deste certificado não confere com o identificador dele, por isso não o mostramos nem o
        oferecemos para compartilhar. A página de verificação também o mostra como inválido.
      </p>
      <Link
        href={`${ROUTES.RESULTS}/${assessmentId}`}
        className="w-fit text-sm font-medium text-link underline underline-offset-4 hover:no-underline"
      >
        Ver relatório da avaliação
      </Link>
    </article>
  );
}

const STATUS_ICONS: Record<DashboardEndedStatus, ReactNode> = {
  passed: <CircleCheck aria-hidden className="size-4 text-success" />,
  not_passed: <CircleX aria-hidden className="size-4 text-muted-foreground" />,
  abandoned: <Ban aria-hidden className="size-4 text-muted-foreground" />,
};

/**
 * Whether an assessment has a certificate, from the certificate list (the assessment list carries none):
 * "none" only once every page is loaded and none names it; "unknown" while the list is loading, unavailable
 * or has more pages.
 */
type CertificateState = "issued" | "none" | "unknown";
type CertificateLookup = (assessmentId: string) => CertificateState;

function certificateLookup(certificates: DashboardSection<DashboardCertificateList>): CertificateLookup {
  if (certificates.status !== "ready") return () => "unknown";
  const issued = new Set(certificates.data.items.map((certificate) => certificate.assessmentId));
  const complete = certificates.data.more === null;
  return (assessmentId) => (issued.has(assessmentId) ? "issued" : complete ? "none" : "unknown");
}

/** Passed, with no certificate issued yet (for example, no name saved): the results page issues it. */
function awaitsCertificate(entry: DashboardHistoryEntry, certificate: CertificateLookup): boolean {
  return entry.status === "passed" && certificate(entry.assessmentId) === "none";
}

interface EntryProps {
  entry: DashboardHistoryEntry;
  certificate: CertificateLookup;
}

function EndedStatus({ entry, certificate }: EntryProps) {
  const { status } = entry;
  return (
    <span className="inline-flex flex-col gap-0.5">
      <span className={cn("inline-flex items-center gap-1.5", status === "passed" && "font-medium text-success")}>
        {STATUS_ICONS[status]}
        {ENDED_STATUS_LABELS[status]}
      </span>
      {awaitsCertificate(entry, certificate) && <span className="text-xs text-muted-foreground">Certificado ainda não emitido</span>}
    </span>
  );
}

/**
 * "Emitir certificado" for a pass known to have none, "Ver resultado" for a pass whose certificate is not
 * known yet (the results page shows or issues it), else "Ver relatório" when a report is stored.
 */
function entryLabel(entry: DashboardHistoryEntry, certificate: CertificateLookup): string | null {
  if (entry.status === "passed") {
    const state = certificate(entry.assessmentId);
    if (state === "none") return "Emitir certificado";
    if (state === "unknown") return "Ver resultado";
  }
  return entry.hasReport ? "Ver relatório" : null;
}

function EntryLink({ entry, certificate }: EntryProps) {
  const label = entryLabel(entry, certificate);
  if (label === null) return null;
  return (
    <Link
      href={`${ROUTES.RESULTS}/${entry.assessmentId}`}
      className="font-medium text-link underline underline-offset-4 hover:no-underline"
    >
      {label}
      <span className="sr-only">: {TRACK_LABELS[entry.track]}, {formatStartDate(entry.startedAt)}</span>
    </Link>
  );
}

function History({ overview, certificate }: { overview: DashboardOverview; certificate: CertificateLookup }) {
  if (overview.history.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        {overview.current ? "As avaliações concluídas aparecem aqui." : "Você ainda não fez nenhuma avaliação."}
      </p>
    );
  }
  return (
    <>
      {/* From 640 px: a table. Below: one card per assessment. */}
      <Table className="hidden sm:table">
        <TableHeader>
          <TableRow>
            <TableHead>Trilha</TableHead>
            <TableHead>Data</TableHead>
            <TableHead>Situação</TableHead>
            <TableHead>
              <span className="sr-only">Relatório</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {overview.history.map((entry) => (
            <TableRow key={entry.assessmentId}>
              <TableCell>{TRACK_LABELS[entry.track]}</TableCell>
              <TableCell className="font-mono">{formatStartDate(entry.startedAt)}</TableCell>
              <TableCell>
                <EndedStatus entry={entry} certificate={certificate} />
              </TableCell>
              <TableCell className="text-right">
                <EntryLink entry={entry} certificate={certificate} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <ul className="flex flex-col divide-y divide-border border-y border-border sm:hidden">
        {overview.history.map((entry) => (
          <li key={entry.assessmentId} className="flex flex-col gap-1 py-3 text-sm">
            <span className="font-medium">{TRACK_LABELS[entry.track]}</span>
            <span className="font-mono text-muted-foreground">{formatStartDate(entry.startedAt)}</span>
            <EndedStatus entry={entry} certificate={certificate} />
            <EntryLink entry={entry} certificate={certificate} />
          </li>
        ))}
      </ul>
    </>
  );
}

function SectionBody<T>({
  section,
  unavailable,
  failed,
  skeleton,
  children,
}: {
  section: DashboardSection<T>;
  unavailable: string;
  failed: string;
  skeleton: ReactNode;
  children: (data: T) => ReactNode;
}) {
  switch (section.status) {
    case "loading":
      return <div aria-busy="true">{skeleton}</div>;
    case "unavailable":
      return (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
          {unavailable}
        </p>
      );
    case "failed":
      return (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-col items-start gap-3">
            {failed} Tente de novo em alguns minutos.
            <Button variant="outline" className="h-11 sm:h-9" onClick={section.retry}>
              Tentar de novo
            </Button>
          </AlertDescription>
        </Alert>
      );
    case "ready":
      return children(section.data);
  }
}
