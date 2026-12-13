"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ChallengeStatement } from "@/components/assessment/challengeStatement";
import { PartNavigation } from "@/components/assessment/partNavigation";
import { SqlEditor } from "@/components/assessment/sqlEditor";
import { SubmitSolutionDialog } from "@/components/assessment/submitSolutionDialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { useDrafts } from "@/hooks/useDrafts";
import { useSubmitSolution } from "@/hooks/useSubmitSolution";
import type { ChallengeAssessment } from "@/schemas/assessment";
import { isPartAnswered } from "@/utils/challengeDrafts";

type ChallengeWorkspaceProps = { challenge: ChallengeAssessment };

/**
 * The loaded challenge: the parts, one at a time, in any order (BR-020), each with its own draft, and one
 * submission of every part. Rendered only once the challenge has loaded, so the drafts start from it.
 */
export function ChallengeWorkspace({ challenge }: ChallengeWorkspaceProps) {
  const { id: sessionId, scenario, parts } = challenge;
  const { drafts, setDraft, clear } = useDrafts(sessionId, parts);
  const [current, setCurrent] = useState(parts[0]?.number ?? 1);
  const router = useRouter();
  const submission = useSubmitSolution();
  // After a successful send the page is already on its way to the interview: keep everything locked.
  const sending = submission.isPending || submission.isSuccess;

  const index = Math.max(
    0,
    parts.findIndex((part) => part.number === current),
  );
  const part = parts[index];
  if (!part) return null;

  const isAnswered = (number: number) => {
    const target = parts.find((candidate) => candidate.number === number);
    return target !== undefined && isPartAnswered(target, drafts[number] ?? "");
  };
  const unanswered = parts.filter((candidate) => !isAnswered(candidate.number)).map(({ number }) => number);
  const previous = parts[index - 1];
  const next = parts[index + 1];

  function handleSubmit() {
    submission.mutate(
      { sessionId, parts: parts.map(({ number }) => ({ number, code: drafts[number] ?? "" })) },
      {
        onSuccess: () => {
          // Sent: the drafts are not needed any more, and must not stay on a shared computer.
          clear();
          router.push(`${ROUTES.ASSESSMENT}/${sessionId}/interview`);
        },
      },
    );
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-2">
        <PartNavigation parts={parts} current={part.number} isAnswered={isAnswered} onSelect={setCurrent} />
        <p className="text-sm text-muted-foreground">
          Parte {part.number} de {parts.length}
        </p>
      </div>
      <main className="grid flex-1 lg:min-h-0 lg:grid-cols-2 lg:grid-rows-1">
        <div className="flex flex-col gap-8 overflow-y-auto border-b border-border p-4 lg:border-r lg:border-b-0 lg:p-6">
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Cenário</h2>
            <p className="text-base leading-relaxed">{scenario}</p>
          </section>
          {/* A key per part: each part opens on its own first table. */}
          <ChallengeStatement key={part.number} statement={part.statement} tables={part.tables} />
        </div>
        <div className="h-96 lg:h-auto">
          <SqlEditor
            path={`parte-${part.number}.sql`}
            value={drafts[part.number] ?? part.starterCode}
            onChange={(code) => setDraft(part.number, code)}
            readOnly={sending}
          />
        </div>
      </main>
      <footer className="flex flex-col gap-3 border-t border-border px-4 py-3 sm:flex-row sm:items-center">
        <div className="flex gap-2">
          <Button
            variant="outline"
            disabled={previous === undefined}
            onClick={() => previous && setCurrent(previous.number)}
            className="h-11 sm:h-9"
          >
            <ChevronLeft aria-hidden />
            Anterior
          </Button>
          <Button
            variant="outline"
            disabled={next === undefined}
            onClick={() => next && setCurrent(next.number)}
            className="h-11 sm:h-9"
          >
            Próxima
            <ChevronRight aria-hidden />
          </Button>
        </div>
        {submission.isError && (
          <Alert variant="destructive" className="sm:max-w-xl">
            <AlertTitle>Sua solução não foi enviada.</AlertTitle>
            <AlertDescription>Ela continua no editor. Tente de novo em alguns minutos.</AlertDescription>
          </Alert>
        )}
        <div className="sm:ml-auto">
          <SubmitSolutionDialog
            disabled={unanswered.length === parts.length}
            unanswered={unanswered}
            pending={sending}
            onConfirm={handleSubmit}
          />
        </div>
      </footer>
    </>
  );
}
