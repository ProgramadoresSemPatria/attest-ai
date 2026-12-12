"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { ChallengeStatement } from "@/components/assessment/challengeStatement";
import { SqlEditor } from "@/components/assessment/sqlEditor";
import { SubmitSolutionDialog } from "@/components/assessment/submitSolutionDialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ROUTES } from "@/constants/routes";
import { useSubmitSolution } from "@/hooks/useSubmitSolution";
import type { OpenChallenge } from "@/schemas/assessment";
import { getErrorMessage } from "@/utils/errorMessage";

type ChallengeWorkspaceProps = { challenge: OpenChallenge };

const isBlank = (code: string) => code.trim() === "";

/**
 * The challenge: one tab per part, each with its statement and tables beside its own editor, seeded with the
 * part's starter query. Every part's query goes in one submission, in part order (`docs/assessment-api.md`).
 */
export function ChallengeWorkspace({ challenge }: ChallengeWorkspaceProps) {
  const { id: sessionId, scenario, parts } = challenge;
  const [codes, setCodes] = useState(() => parts.map((part) => part.starterCode));
  const [active, setActive] = useState(String(parts[0]?.number ?? 1));
  const router = useRouter();
  const submission = useSubmitSolution();
  const outcome = submission.data?.status;
  // After a send that moved the assessment on, the page is on its way: keep everything locked.
  const sending = submission.isPending || (outcome !== undefined && outcome !== "running");
  const blankParts = parts.filter((_, index) => isBlank(codes[index] ?? ""));
  const multiple = parts.length > 1;

  function setCode(index: number, code: string) {
    setCodes((current) => current.map((value, at) => (at === index ? code : value)));
  }

  function handleSubmit() {
    submission.mutate(
      { sessionId, solutions: codes },
      {
        onSuccess: ({ status }) => {
          if (status === "finished") router.push(`${ROUTES.RESULTS}/${sessionId}`);
          if (status === "already_submitted") toast.info("Uma solução já tinha sido enviada. A entrevista segue com ela.");
          if (status === "submitted" || status === "already_submitted") {
            router.push(`${ROUTES.ASSESSMENT}/${sessionId}/interview`);
          }
        },
      },
    );
  }

  return (
    <>
      <Tabs value={active} onValueChange={(value) => setActive(String(value))} className="flex flex-1 flex-col gap-0 lg:min-h-0">
        {multiple && (
          <div className="border-b border-border px-4 py-2 lg:px-6">
            <TabsList aria-label="Partes do desafio">
              {parts.map((part, index) => (
                <TabsTrigger key={part.number} value={String(part.number)}>
                  Parte {part.number}
                  {isBlank(codes[index] ?? "") && <span className="text-muted-foreground"> · vazia</span>}
                </TabsTrigger>
              ))}
            </TabsList>
          </div>
        )}
        {parts.map((part, index) => (
          <TabsContent
            key={part.number}
            value={String(part.number)}
            keepMounted
            className="grid flex-1 grid-cols-1 lg:min-h-0 lg:grid-cols-2 lg:grid-rows-1"
          >
            <div className="overflow-y-auto border-b border-border p-4 lg:border-r lg:border-b-0 lg:p-6">
              <ChallengeStatement scenario={scenario} part={part} partCount={parts.length} />
            </div>
            <div className="h-96 lg:h-auto">
              <SqlEditor
                value={codes[index] ?? ""}
                onChange={(code) => setCode(index, code)}
                readOnly={sending}
                ariaLabel={multiple ? `Editor SQL da parte ${part.number}` : "Editor SQL"}
              />
            </div>
          </TabsContent>
        ))}
      </Tabs>
      <footer className="flex flex-col gap-3 border-t border-border px-4 py-3 sm:flex-row sm:items-center sm:justify-end">
        {submission.isError && (
          <Alert variant="destructive" className="sm:mr-auto sm:max-w-xl">
            <AlertTitle>Sua solução não foi enviada.</AlertTitle>
            <AlertDescription>{getErrorMessage(submission.error)} Ela continua no editor.</AlertDescription>
          </Alert>
        )}
        {outcome === "running" && (
          <Alert className="sm:mr-auto sm:max-w-xl">
            <AlertTitle>Sua solução ainda está sendo executada.</AlertTitle>
            <AlertDescription>Envie de novo em alguns instantes: ela não é executada duas vezes.</AlertDescription>
          </Alert>
        )}
        {multiple && blankParts.length > 0 && !submission.isError && outcome !== "running" && (
          <p className="text-sm text-muted-foreground sm:mr-auto">
            Escreva a consulta {blankParts.length === 1 ? "da parte" : "das partes"}{" "}
            {blankParts.map((part) => part.number).join(" e ")} antes de enviar.
          </p>
        )}
        <SubmitSolutionDialog disabled={blankParts.length > 0} pending={sending} onConfirm={handleSubmit} />
      </footer>
    </>
  );
}
