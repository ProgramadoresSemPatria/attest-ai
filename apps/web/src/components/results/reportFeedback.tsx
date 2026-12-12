import type { ReactNode } from "react";

import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import type { Feedback, FeedbackPoint } from "@/schemas/assessmentResults";
import { keyedByContent } from "@/utils/assessmentResults";

export const FEEDBACK_TITLE_ID = "results-feedback-title";

const POINT_PARTS = ["strengths", "mistakes", "improvements"] as const;

type ReportFeedbackProps = { feedback: Feedback };

/**
 * The feedback's four parts (BR-015), as FastAPI stored them: three lists of points, each with what it is
 * based on in the candidate's own code or answers, and the topics to study. Plain text only: React escapes
 * it, and nothing renders it as Markdown or code, so nothing in it can turn into a code block.
 */
export function ReportFeedback({ feedback }: ReportFeedbackProps) {
  return (
    <section aria-labelledby={FEEDBACK_TITLE_ID} className="flex flex-col gap-4">
      <h2 id={FEEDBACK_TITLE_ID} className="text-base font-medium">
        {COPY.feedback}
      </h2>
      <div className="grid gap-4 sm:grid-cols-2">
        {POINT_PARTS.map((part) => (
          <FeedbackCard key={part} title={COPY.feedbackParts[part]}>
            {feedback[part].length === 0 ? (
              <Empty />
            ) : (
              <ul className="flex flex-col gap-3">
                {keyedByContent(feedback[part], (point) => `${point.text}\u0000${point.evidence}`).map(
                  ({ key, item }) => (
                    <FeedbackItem key={key} point={item} />
                  ),
                )}
              </ul>
            )}
          </FeedbackCard>
        ))}
        <FeedbackCard title={COPY.feedbackParts.recommendations}>
          {feedback.recommendations.length === 0 ? (
            <Empty />
          ) : (
            <ul className="flex list-disc flex-col gap-1.5 pl-4 text-sm">
              {keyedByContent(feedback.recommendations, (topic) => topic).map(({ key, item }) => (
                <li key={key} className="text-pretty">
                  {item}
                </li>
              ))}
            </ul>
          )}
        </FeedbackCard>
      </div>
      <p className="text-xs text-pretty text-muted-foreground">{COPY.feedbackFooter}</p>
    </section>
  );
}

function FeedbackCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-border p-4">
      <h3 className="text-sm font-medium">{title}</h3>
      {children}
    </div>
  );
}

function Empty() {
  return <p className="text-sm text-muted-foreground">{COPY.feedbackEmpty}</p>;
}

function FeedbackItem({ point }: { point: FeedbackPoint }) {
  return (
    <li className="flex flex-col gap-1">
      <p className="text-sm text-pretty whitespace-pre-line">{point.text}</p>
      {point.evidence ? (
        <p className="text-xs text-pretty whitespace-pre-line text-muted-foreground">
          {COPY.evidence}: {point.evidence}
        </p>
      ) : null}
    </li>
  );
}
