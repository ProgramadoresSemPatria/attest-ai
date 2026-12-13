import type { AssessmentStatus, Interview } from "@/schemas/assessment";
import type { AssessmentAnswer, TurnAnswer } from "@/schemas/assessmentJourney";

/** Statuses in which the interview takes no more answers: the grade, or the end, comes next. */
const AFTER_INTERVIEW: ReadonlySet<AssessmentStatus> = new Set(["pending", "passed", "not_passed", "abandoned"]);

/** The open turn: the last one, while it has no answer. */
export function openTurn(view: AssessmentAnswer): TurnAnswer | null {
  const last = view.turns.at(-1);
  return last && last.answer === null ? last : null;
}

/**
 * The interview as FastAPI stored it, in the screen's shape. Nothing is decided here: an interview FastAPI
 * marked finished, or an assessment past it, takes no more answers; nothing submitted is the challenge's step;
 * a turn without an answer is the question; otherwise the next question is still to be written. The question's
 * text and the cited snippet are passed through as text; a prepared question cites no code.
 */
export function toInterview(view: AssessmentAnswer): Interview {
  const { track } = view;
  if (view.interview_finished || AFTER_INTERVIEW.has(view.status)) return { status: "finished", track };
  if (view.submission === null) return { status: "not_submitted", track };
  const open = openTurn(view);
  if (!open) return { status: "waiting", track };
  return {
    status: "question",
    track,
    question: {
      number: open.turn,
      total: Math.max(view.questions_total, open.turn),
      part: open.part,
      quotedCode: open.citation?.snippet ?? null,
      text: open.question,
    },
  };
}
