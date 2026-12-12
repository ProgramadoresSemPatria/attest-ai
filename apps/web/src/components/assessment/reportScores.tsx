import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress";
import type { ReportScores as Scores } from "@/schemas/assessment";

const SCORE_LABELS = [
  ["technical", "Competência técnica"],
  ["reasoning", "Raciocínio"],
  ["independence", "Independence Score"],
] as const;

type ReportScoresProps = { finalScore: number; scores: Scores };

/** The final score and the three scores, each 0 to 100, exactly as the server computed them (BR-007). */
export function ReportScores({ finalScore, scores }: ReportScoresProps) {
  return (
    <section aria-labelledby="report-scores" className="flex flex-col gap-5">
      <h2 id="report-scores" className="sr-only">
        Notas
      </h2>
      <p className="flex items-baseline gap-3">
        <span className="text-sm text-muted-foreground">Nota final</span>
        <span className="text-4xl font-semibold tabular-nums">{finalScore}</span>
      </p>
      <div className="flex flex-col gap-4">
        {SCORE_LABELS.map(([key, label]) => (
          <Progress key={key} value={scores[key]} getAriaValueText={() => `${scores[key]} de 100`}>
            <ProgressLabel>{label}</ProgressLabel>
            <ProgressValue>{(_formatted, value) => value}</ProgressValue>
          </Progress>
        ))}
      </div>
    </section>
  );
}
