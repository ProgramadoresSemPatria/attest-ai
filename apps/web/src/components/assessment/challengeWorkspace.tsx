"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";
import { toast } from "sonner";

import { ChallengeDocumentation } from "@/components/assessment/challengeDocumentation";
import { ChallengePartsBar } from "@/components/assessment/challengePartsBar";
import { ChallengeBrief, ChallengeMaterials } from "@/components/assessment/challengeStatement";
import { type ChallengeView, ChallengeViewSwitch } from "@/components/assessment/challengeViewSwitch";
import { CodeEditor } from "@/components/assessment/codeEditor";
import { PartRunner } from "@/components/assessment/partRunner";
import { SubmitSolutionDialog } from "@/components/assessment/submitSolutionDialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import { ROUTES } from "@/constants/routes";
import { cn } from "@/lib/utils";
import { useChallengeTelemetry } from "@/hooks/useChallengeTelemetry";
import { useDrafts } from "@/hooks/useDrafts";
import { useSubmitSolution } from "@/hooks/useSubmitSolution";
import type { ChallengePart, OpenChallenge } from "@/schemas/assessment";
import { getErrorMessage } from "@/utils/errorMessage";

type ChallengeWorkspaceProps = {
  challenge: OpenChallenge;
  /** Shown in the bar above the parts, on every screen size (the camera preview, BR-021). */
  toolbarAction?: ReactNode;
};

const isBlank = (code: string) => code.trim() === "";

/**
 * A part FastAPI will count unanswered: blank, or still its starter code (`docs/assessment-api.md`). Only a
 * hint for the candidate: FastAPI decides.
 */
const isUnanswered = (code: string, part: ChallengePart) => isBlank(code) || code.trim() === part.starterCode.trim();

const LANGUAGE_LABELS = { sql: "SQL", typescript: "TypeScript", python: "Python" } as const;

/**
 * The challenge: one tab per part, each with its statement and what it gives to work on beside its own editor,
 * seeded with the part's starter code, and a run on the visible data or tests. Every part's code goes in one
 * submission, in part order, blank ones included (`docs/assessment-api.md`). Below `md` the part shows one section
 * at a time (statement, tables or files, editor) and the submit bar stays at the bottom; every section stays
 * mounted, so the editor keeps its code and undo history.
 *
 * The track's documentation (BR-005, D-13) is one more view on a phone and a button on wider screens, where it
 * takes the statement's place beside the editor. It loads only once asked for, and then stays mounted for every
 * part, so moving between parts keeps the page it was on.
 */
export function ChallengeWorkspace({ challenge, toolbarAction }: ChallengeWorkspaceProps) {
  const { id: sessionId, track, scenario, parts } = challenge;
  // Each part's code, kept in this browser too: moving between parts or reloading keeps it (BR-020).
  const { codes, setCode, clear } = useDrafts(sessionId, parts);
  // Pastes, the page left and the time, sent with the solutions (BR-005).
  const telemetry = useChallengeTelemetry(sessionId);
  const [active, setActive] = useState(String(parts[0]?.number ?? 1));
  // On a phone, one section of the part at a time; wider screens show them all and ignore it.
  const [view, setView] = useState<ChallengeView>("brief");
  // Wider screens: the documentation in place of the statement and tables.
  const [docsOpen, setDocsOpen] = useState(false);
  // The frame is only loaded once the candidate asks for it, on either screen.
  const [docsLoaded, setDocsLoaded] = useState(false);

  function changeView(next: ChallengeView) {
    if (next === "docs") setDocsLoaded(true);
    setView(next);
  }

  function toggleDocs() {
    setDocsLoaded(true);
    setDocsOpen((open) => !open);
  }
  const activePart = parts.find((part) => String(part.number) === active) ?? parts[0];
  const router = useRouter();
  const submission = useSubmitSolution();
  const outcome = submission.data?.status;
  // After a send that moved the assessment on, the page is on its way: keep everything locked.
  const sending = submission.isPending || (outcome !== undefined && outcome !== "running");
  const unanswered = parts.filter((part, index) => isUnanswered(codes[index] ?? "", part)).map((part) => part.number);
  const multiple = parts.length > 1;

  function handleSubmit() {
    submission.mutate(
      { sessionId, solutions: codes, telemetry: telemetry.snapshot() },
      {
        onSuccess: ({ status }) => {
          // Taken: the drafts and the telemetry are not needed any more, and must not stay on a shared computer.
          if (status !== "running") {
            clear();
            telemetry.clear();
          }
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
      <div className={cn("flex flex-1 flex-col lg:min-h-0", docsOpen && "lg:grid lg:grid-cols-2 lg:grid-rows-1")}>
        {docsLoaded && (
          <ChallengeDocumentation
            track={track}
            className={cn(
              // On a phone, below the switch, so going back to the editor is one tap away.
              "h-[70dvh] max-md:order-last md:h-[32rem] md:border-b md:border-border lg:h-auto lg:border-r lg:border-b-0",
              view !== "docs" && "max-md:hidden",
              !docsOpen && "md:hidden",
            )}
          />
        )}
        <Tabs
          value={active}
          onValueChange={(value) => setActive(String(value))}
          className={cn("flex flex-1 flex-col gap-0 lg:min-h-0", view === "docs" && "max-md:flex-none")}
        >
          <ChallengePartsBar
            track={track}
            parts={parts}
            codes={codes}
            docsOpen={docsOpen}
            onToggleDocs={toggleDocs}
            action={toolbarAction}
          />
          <div className="border-b border-border px-4 py-2 md:hidden">
            <ChallengeViewSwitch
              view={view}
              onChange={changeView}
              materialsLabel={activePart?.kind === "sql" ? "Tabelas" : "Arquivos"}
            />
          </div>
          {parts.map((part, index) => (
            <TabsContent
              key={part.number}
              value={String(part.number)}
              keepMounted
              className={cn(
                "grid flex-1 grid-cols-1 lg:min-h-0 lg:grid-rows-1",
                !docsOpen && "lg:grid-cols-2",
                view === "docs" && "max-md:hidden",
              )}
            >
              <div
                className={cn(
                  "flex flex-col gap-8 overflow-y-auto border-border p-4 md:border-b lg:border-r lg:border-b-0 lg:p-6",
                  view === "editor" && "max-md:hidden",
                  docsOpen && "lg:hidden",
                )}
              >
                <div className={cn(view !== "brief" && "max-md:hidden")}>
                  <ChallengeBrief scenario={scenario} part={part} partCount={parts.length} />
                </div>
                <div className={cn(view !== "materials" && "max-md:hidden")}>
                  <ChallengeMaterials part={part} />
                </div>
              </div>
              <div className={cn("flex flex-col lg:min-h-0", view !== "editor" && "max-md:hidden")}>
                <div className="h-96 lg:h-auto lg:min-h-0 lg:flex-1">
                  <CodeEditor
                    language={part.kind}
                    value={codes[index] ?? ""}
                    onChange={(code) => setCode(index, code)}
                    onPaste={telemetry.recordPaste}
                    readOnly={sending}
                    workspace={
                      part.kind === "sql" ? undefined : { folder: `${sessionId}/part-${part.number}`, files: part.files }
                    }
                    ariaLabel={
                      multiple
                        ? `Editor ${LANGUAGE_LABELS[part.kind]} da parte ${part.number}`
                        : `Editor ${LANGUAGE_LABELS[part.kind]}`
                    }
                  />
                </div>
                <PartRunner sessionId={sessionId} part={part.number} code={codes[index] ?? ""} disabled={sending} />
              </div>
            </TabsContent>
          ))}
        </Tabs>
      </div>
      <footer className="flex flex-col gap-3 border-t border-border bg-background px-4 py-3 max-md:sticky max-md:bottom-0 max-md:z-10 sm:flex-row sm:items-center sm:justify-end">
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
        <SubmitSolutionDialog
          pending={sending}
          unansweredParts={unanswered}
          partCount={parts.length}
          onConfirm={handleSubmit}
        />
      </footer>
    </>
  );
}
