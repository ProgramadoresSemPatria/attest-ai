import type { Interview } from "@/schemas/assessment";
import type { InterviewViewAnswer, TurnAnswer } from "@/schemas/assessmentJourney";

/** The open turn: the last one, while it has no answer. */
export function openTurn(view: InterviewViewAnswer): TurnAnswer | null {
  const last = view.turns.at(-1);
  return last && last.answer === null ? last : null;
}

/**
 * The interview as FastAPI stored it, in the screen's shape. Nothing is decided here: an interview FastAPI
 * marked finished, or an assessment that already ended, takes no more answers; a turn without an answer is
 * the question; a solution with no open question is waiting for one; no solution is the challenge's step.
 * The question's text and the cited snippet are the candidate's own content, passed through as text.
 */
export function toInterview(view: InterviewViewAnswer): Interview {
  const { track } = view;
  if (view.interviewFinished || view.status !== "in_progress") return { status: "finished", track };
  if (view.submission === null) return { status: "not_submitted", track };
  const open = openTurn(view);
  if (!open) return { status: "waiting", track };
  return {
    status: "question",
    track,
    question: { number: open.turn, quotedCode: open.citation.snippet, text: open.question },
  };
}
