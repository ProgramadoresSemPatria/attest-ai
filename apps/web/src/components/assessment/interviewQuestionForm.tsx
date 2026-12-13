import { Loader2 } from "lucide-react";
import type { FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import type { InterviewQuestion } from "@/schemas/assessment";

type InterviewQuestionFormProps = {
  question: InterviewQuestion;
  answer: string;
  onAnswerChange: (answer: string) => void;
  pending: boolean;
  onSubmit: () => void;
};

/**
 * One question: the quoted code (none for a prepared question, asked when no AI answered), the question and the
 * answer field. The server decides what comes next.
 */
export function InterviewQuestionForm({
  question,
  answer,
  onAnswerChange,
  pending,
  onSubmit,
}: InterviewQuestionFormProps) {
  const empty = answer.trim() === "";

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pending && !empty) onSubmit();
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <p className="text-sm text-muted-foreground">
          Pergunta {question.number} de {question.total}
        </p>
        <p className="text-xs text-muted-foreground">
          {question.quotedCode === null
            ? `Pergunta preparada sobre a parte ${question.part} do desafio`
            : "Pergunta gerada por IA a partir do seu código"}
        </p>
      </div>
      {question.quotedCode !== null && (
        <div className="flex flex-col gap-2">
          <p className="text-sm">Sobre este trecho do seu código, na parte {question.part}:</p>
          <pre className="overflow-x-auto rounded-md border border-border bg-muted p-3 font-mono text-sm">
            <code>{question.quotedCode}</code>
          </pre>
        </div>
      )}
      <h1 className="text-lg font-medium text-balance">{question.text}</h1>
      <Field>
        <FieldLabel htmlFor="interview-answer">Sua resposta</FieldLabel>
        <Textarea
          id="interview-answer"
          value={answer}
          onChange={(event) => onAnswerChange(event.target.value)}
          readOnly={pending}
          maxLength={4000}
          rows={6}
          aria-describedby="interview-answer-help"
        />
        <FieldDescription id="interview-answer-help">Explique com suas palavras.</FieldDescription>
      </Field>
      <div className="flex justify-end">
        <Button type="submit" disabled={empty || pending} aria-busy={pending} className="h-11 sm:h-9">
          {pending ? (
            <>
              <Loader2 className="animate-spin" aria-hidden />
              Enviando…
            </>
          ) : (
            "Responder"
          )}
        </Button>
      </div>
    </form>
  );
}