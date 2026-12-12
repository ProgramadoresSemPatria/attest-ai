"use client";

import { CircleCheck, CircleX, Loader2, Play } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { useRunPart } from "@/hooks/useRunPart";
import type { PartRun, ResultCell } from "@/schemas/assessment";
import { keyedByContent } from "@/utils/assessmentResults";
import { getErrorMessage } from "@/utils/errorMessage";

type PartRunnerProps = {
  sessionId: string;
  part: number;
  /** The code in the part's editor now: what runs. */
  code: string;
  /** While the submission is on its way: nothing runs. */
  disabled: boolean;
};

/**
 * Runs the part's code on its visible data or tests only, without submitting (BR-019), and shows what that
 * showed. Hidden tests run only at submission, so passing here is no result: FastAPI decides at submission.
 */
export function PartRunner({ sessionId, part, code, disabled }: PartRunnerProps) {
  const run = useRunPart();
  return (
    <div className="flex max-h-72 flex-col gap-3 overflow-y-auto border-t border-border px-4 py-3">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="outline"
          size="sm"
          className="h-11 sm:h-8"
          disabled={disabled || run.isPending}
          aria-busy={run.isPending || undefined}
          onClick={() => run.mutate({ sessionId, part, code })}
        >
          {run.isPending ? <Loader2 aria-hidden className="animate-spin" /> : <Play aria-hidden />}
          {run.isPending ? "Executando…" : "Executar"}
        </Button>
        <p className="text-xs text-muted-foreground">Só os dados e testes visíveis. Nada é enviado.</p>
      </div>
      <div aria-live="polite" className="flex flex-col gap-3">
        {run.isError && <p className="text-sm text-destructive">{getErrorMessage(run.error)}</p>}
        {run.data && !run.isPending && <RunResult run={run.data} />}
      </div>
    </div>
  );
}

function RunResult({ run }: { run: PartRun }) {
  return (
    <>
      <p className="flex items-center gap-2 text-sm">
        {run.visiblePass ? (
          <CircleCheck aria-hidden className="size-4 text-success" />
        ) : (
          <CircleX aria-hidden className="size-4 text-destructive" />
        )}
        {run.visiblePass ? "Passou nas verificações visíveis." : "Não passou nas verificações visíveis."}
      </p>
      {run.error !== null && (
        <pre className="overflow-x-auto rounded-md border border-border bg-muted/40 p-3 font-mono text-xs whitespace-pre-wrap">
          {run.error}
        </pre>
      )}
      {run.rows !== null && <ResultRows rows={run.rows} truncated={run.truncated} />}
    </>
  );
}

function ResultRows({ rows, truncated }: { rows: ResultCell[][]; truncated: boolean }) {
  if (rows.length === 0) return <p className="text-sm text-muted-foreground">A consulta não devolveu linhas.</p>;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted-foreground">
        {truncated ? `Primeiras ${rows.length} linhas do resultado.` : `${rows.length} ${rows.length === 1 ? "linha" : "linhas"}.`}
      </p>
      <Table>
        <TableBody>
          {keyedByContent(rows, (row) => JSON.stringify(row)).map(({ key, item: row }) => (
            // A result row has no id: its values are its key, numbered when a row repeats.
            <TableRow key={key}>
              {keyedByContent(row, (cell) => JSON.stringify(cell)).map(({ key: cellKey, item: cell }) => (
                <TableCell key={cellKey} className="font-mono">
                  {cell === null ? <span className="text-muted-foreground">NULL</span> : String(cell)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
