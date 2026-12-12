import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress";
import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";
import type { ReportScores as Scores } from "@/schemas/assessmentResults";
import { SCORE_LABELS, SCORE_MAX } from "@/utils/certificateSummary";

export const SCORES_TITLE_ID = "results-scores-title";

type ReportScoresProps = { scores: Scores };

/**
 * The final score and the three scores, each 0 to 100, exactly as FastAPI stored them (BR-007): nothing here
 * weighs or combines them. Every bar uses the same data blue as the certificate sheet and the verification
 * page (BR-005: the Independence Score is not singled out).
 */
export function ReportScores({ scores }: ReportScoresProps) {
  return (
    <section aria-labelledby={SCORES_TITLE_ID} className="flex flex-col gap-5">
      <h2 id={SCORES_TITLE_ID} className="sr-only">
        {COPY.scores} {COPY.scoresRange}
      </h2>
      <p className="flex items-baseline gap-3">
        <span className="text-sm text-muted-foreground">{COPY.finalScore}</span>
        <span className="text-4xl font-semibold tabular-nums">
          {scores.finalScore}
          <span className="sr-only"> de {SCORE_MAX}</span>
        </span>
      </p>
      <div className="flex flex-col gap-4">
        {SCORE_LABELS.map(({ key, label }) => (
          <Progress
            key={key}
            value={scores[key]}
            min={0}
            max={SCORE_MAX}
            getAriaValueText={() => `${scores[key]} de ${SCORE_MAX}`}
            className="**:data-[slot=progress-indicator]:bg-chart-1"
          >
            <ProgressLabel>{label}</ProgressLabel>
            <ProgressValue>{(_formatted, value) => value}</ProgressValue>
          </Progress>
        ))}
      </div>
    </section>
  );
}
