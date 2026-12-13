"use client";

import { Loader2 } from "lucide-react";
import { redirect } from "next/navigation";

import { CertificateBlock } from "@/components/assessment/certificateBlock";
import { ReportFeedback } from "@/components/assessment/reportFeedback";
import { ReportScores } from "@/components/assessment/reportScores";
import { ReportSkeleton } from "@/components/assessment/reportSkeleton";
import { AppHeader } from "@/components/header/appHeader";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { useReport } from "@/hooks/useReport";

// Dates as the candidate reads them in Brazil, whatever the server's time zone.
const DATE = new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo" });
const DAY_AND_MONTH = new Intl.DateTimeFormat("pt-BR", {
  timeZone: "America/Sao_Paulo",
  day: "2-digit",
  month: "2-digit",
});

type ResultsPageClientProps = { sessionId: string };

export function ResultsPageClient({ sessionId }: ResultsPageClientProps) {
  const report = useReport(sessionId);
  const status = report.error?.data?.httpStatus;

  // No session: same as the other pages.
  if (status === 401) redirect(ROUTES.LOGIN);

  if (report.isPending) {
    return (
      <>
        <AppHeader />
        <ReportSkeleton />
      </>
    );
  }

  if (report.isError) {
    // 400 is an id that is not a UUID: to the candidate, it is just an assessment that does not exist.
    const notFound = status === 400 || status === 404;
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="max-w-md text-sm">
            {notFound
              ? "Avaliação não encontrada."
              : "Não foi possível carregar o relatório. Tente de novo em alguns minutos."}
          </p>
          {!notFound && (
            <Button variant="outline" onClick={() => report.refetch()} className="h-11 sm:h-9">
              Tentar de novo
            </Button>
          )}
        </main>
      </>
    );
  }

  const data = report.data;
  const track = TRACK_LABELS[data.track];
  const header = (
    <AppHeader>
      <p className="text-sm text-muted-foreground">{track} · Relatório</p>
    </AppHeader>
  );

  if (data.status === "generating") {
    return (
      <>
        {header}
        <main role="status" className="flex flex-1 items-center justify-center gap-2 px-4 py-16 text-sm">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Estamos avaliando sua solução e suas respostas.
        </main>
      </>
    );
  }

  if (data.status === "pending") {
    return (
      <>
        {header}
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="max-w-md text-sm">
            Seu relatório ainda não está pronto. Nenhum certificado foi emitido. Volte em alguns minutos.
          </p>
          <Button variant="outline" onClick={() => report.refetch()} className="h-11 sm:h-9">
            Atualizar
          </Button>
        </main>
      </>
    );
  }

  const passed = data.status === "passed";

  return (
    <>
      {header}
      <main className="mx-auto flex w-full max-w-180 flex-col gap-8 px-4 py-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-lg font-medium">
            Relatório · {track} · {DATE.format(new Date(data.finishedAt))}
          </h1>
          {passed ? (
            <Badge className="bg-success-muted text-success">Aprovado</Badge>
          ) : (
            <Badge variant="outline">Não aprovado</Badge>
          )}
        </div>
        {data.status === "not_passed" && (
          <Alert>
            <AlertTitle>{data.missingCriterion}</AlertTitle>
            <AlertDescription>
              Nova avaliação de {track} disponível em {DAY_AND_MONTH.format(new Date(data.retryAvailableAt))}.
            </AlertDescription>
          </Alert>
        )}
        <ReportScores finalScore={data.finalScore} scores={data.scores} />
        <ReportFeedback feedback={data.feedback} />
        {data.status === "passed" &&
          (data.certificate ? (
            <CertificateBlock certificate={data.certificate} />
          ) : (
            <Alert>
              <AlertTitle>Aprovado · certificado em emissão.</AlertTitle>
              <AlertDescription className="flex flex-col items-start gap-3">
                Volte em alguns minutos.
                <Button variant="outline" onClick={() => report.refetch()} className="h-11 sm:h-9">
                  Atualizar
                </Button>
              </AlertDescription>
            </Alert>
          ))}
      </main>
    </>
  );
}
