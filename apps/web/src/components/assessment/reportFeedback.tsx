import type { ReportFeedback as Feedback } from "@/schemas/assessment";

const FEEDBACK_PARTS = [
  ["strengths", "O que você fez bem"],
  ["mistakes", "O que deu errado"],
  ["improvements", "O que melhorar"],
  ["recommendations", "O que estudar"],
] as const;

type ReportFeedbackProps = { feedback: Feedback };

/**
 * The feedback's four parts as plain text: never rendered as Markdown or code, so nothing in it can turn
 * into a code block (BR-015).
 */
export function ReportFeedback({ feedback }: ReportFeedbackProps) {
  return (
    <section aria-labelledby="report-feedback" className="flex flex-col gap-4">
      <h2 id="report-feedback" className="text-base font-medium">
        Feedback
      </h2>
      <div className="grid gap-4 sm:grid-cols-2">
        {FEEDBACK_PARTS.map(([key, title]) => (
          <div key={key} className="flex flex-col gap-1.5 rounded-lg border border-border p-4">
            <h3 className="text-sm font-medium">{title}</h3>
            <p className="text-sm text-muted-foreground">{feedback[key]}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
