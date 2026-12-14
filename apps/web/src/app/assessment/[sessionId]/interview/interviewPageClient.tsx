"use client";

import { Loader2 } from "lucide-react";
import { redirect, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { CameraPreview } from "@/components/assessment/cameraPreview";
import { ExamIntegrityGate } from "@/components/assessment/examIntegrityGate";
import { InterviewQuestionForm } from "@/components/assessment/interviewQuestionForm";
import { InterviewSkeleton } from "@/components/assessment/interviewSkeleton";
import { AppHeader } from "@/components/header/appHeader";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { useAnswerQuestion } from "@/hooks/useAnswerQuestion";
import { useAskQuestion } from "@/hooks/useAskQuestion";
import { useExamIntegrity } from "@/hooks/useExamIntegrity";
import { useInterview } from "@/hooks/useInterview";

const UNAVAILABLE =
  "Não foi possível continuar a entrevista agora. Seu progresso está salvo: tente de novo em alguns minutos ou volte pelo painel.";

function answerErrorMessage(status: number | undefined) {
  if (status === 429) return "Muitas tentativas. Aguarde um momento e tente de novo.";
  if (status === 503) return UNAVAILABLE;
  return "Sua resposta não foi enviada. Ela continua no campo: tente de novo em alguns minutos.";
}

type InterviewPageClientProps = { sessionId: string };

export function InterviewPageClient({ sessionId }: InterviewPageClientProps) {
  const interview = useInterview(sessionId);
  const status = interview.error?.data?.httpStatus;
  const [answer, setAnswer] = useState("");
  const router = useRouter();
  const answering = useAnswerQuestion();
  const asking = useAskQuestion();
  const integrity = useExamIntegrity(interview.data?.status === "question");
  const resultsUrl = `${ROUTES.RESULTS}/${sessionId}`;

  // No session: same as the other pages.
  if (status === 401 || answering.error?.data?.httpStatus === 401) redirect(ROUTES.LOGIN);

  if (interview.isPending) {
    return (
      <>
        <AppHeader />
        <InterviewSkeleton />
      </>
    );
  }

  if (interview.isError) {
    // 400 is an id that is not a UUID: to the candidate, it is just an assessment that does not exist.
    const notFound = status === 400 || status === 404;
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="max-w-md text-sm">{notFound ? "Avaliação não encontrada." : UNAVAILABLE}</p>
          {!notFound && (
            <Button variant="outline" onClick={() => interview.refetch()} className="h-11 sm:h-9">
              Tentar de novo
            </Button>
          )}
        </main>
      </>
    );
  }

  const { track } = interview.data;
  const header = (
    <AppHeader>
      <p className="truncate text-sm text-muted-foreground">{TRACK_LABELS[track]} · Entrevista</p>
    </AppHeader>
  );

  if (interview.data.status === "finished") {
    // Opened after the end (a reload, the back button): straight to the report.
    if (!answering.isSuccess) redirect(resultsUrl);
    return (
      <>
        {header}
        <main role="status" className="flex flex-1 items-center justify-center gap-2 px-4 py-16 text-sm">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Entrevista concluída. Gerando seu relatório...
        </main>
      </>
    );
  }

  // No solution yet: the challenge comes first.
  if (interview.data.status === "not_submitted") redirect(`${ROUTES.ASSESSMENT}/${sessionId}`);

  // The solution or the last answer is stored, but the AI failed to write the next question: ask again.
  if (interview.data.status === "waiting") {
    return (
      <>
        {header}
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="max-w-md text-sm">{UNAVAILABLE}</p>
          <Button
            variant="outline"
            disabled={asking.isPending}
            aria-busy={asking.isPending}
            onClick={() => asking.mutate({ sessionId })}
            className="h-11 sm:h-9"
          >
            Tentar de novo
          </Button>
        </main>
      </>
    );
  }

  const { question } = interview.data;

  function handleSubmit() {
    answering.mutate(
      { sessionId, number: question.number, answer },
      {
        onSuccess: (next) => {
          setAnswer("");
          if (next.status === "finished") router.replace(resultsUrl);
        },
        onError: (error) => {
          if (error.data?.httpStatus !== 409) return;
          // The server already has an answer for this question: show where the interview really is.
          setAnswer("");
          answering.reset();
          toast.info("Essa pergunta já tinha sido respondida. Mostrando a pergunta atual.");
          void interview.refetch();
        },
      },
    );
  }

  return (
    <ExamIntegrityGate
      stage="interview"
      blocked={integrity.blocked}
      reason={integrity.reason}
      fullscreenSupported={integrity.fullscreenSupported}
      pending={integrity.pending}
      error={integrity.error}
      onEnter={integrity.enter}
    >
      {header}
      <main className="mx-auto flex w-full max-w-180 flex-col gap-6 px-4 py-8">
        <div className="flex items-center justify-end">
          <CameraPreview stream={integrity.cameraStream} />
        </div>
        <InterviewQuestionForm
          key={question.number}
          question={question}
          answer={answer}
          onAnswerChange={setAnswer}
          pending={answering.isPending}
          onSubmit={handleSubmit}
        />
        {answering.isError && (
          <Alert variant="destructive">
            <AlertDescription>{answerErrorMessage(answering.error.data?.httpStatus)}</AlertDescription>
          </Alert>
        )}
      </main>
    </ExamIntegrityGate>
  );
}
