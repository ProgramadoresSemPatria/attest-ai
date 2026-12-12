import { ERROR_CODES } from "@/constants/errorCodes";
import { hasErrorCode } from "@/utils/errorMessage";
import { httpStatus } from "@/utils/assessmentResults";

/** What the start screen says when "Gerar desafio" failed: always whether anything was started. */
export type StartFailure = { title: string; body: string };

const NOTHING_STARTED = "Nada foi iniciado.";

/**
 * A refusal or error from `assessment.startAssessment`, as the candidate reads it. The BR-014 refusals the
 * candidate acts on (in progress, waiting period) are outcomes, not errors, and never come here.
 */
export function describeStartFailure(error: unknown): StartFailure {
  if (hasErrorCode(error, ERROR_CODES.TOO_MANY_ATTEMPTS) || httpStatus(error) === 429) {
    // BR-010 counts starts per IP, so the candidate may share the count with their network.
    return {
      title: "Muitas avaliações iniciadas a partir da sua rede na última hora.",
      body: `${NOTHING_STARTED} Tente de novo mais tarde.`,
    };
  }
  if (hasErrorCode(error, ERROR_CODES.CHALLENGE_TRACK_UNAVAILABLE)) {
    return { title: "Essa trilha ainda não tem desafio disponível.", body: `${NOTHING_STARTED} Escolha outra trilha.` };
  }
  if (hasErrorCode(error, ERROR_CODES.UPSTREAM_TIMEOUT)) {
    // The BFF stopped waiting; FastAPI may still have stored the assessment. Starting again is safe: an
    // assessment already in progress comes back as such, and the screen opens it.
    return {
      title: "O desafio demorou mais que o esperado.",
      body: "Tente de novo: se ele já tiver sido gerado, você vai direto para ele.",
    };
  }
  if (hasErrorCode(error, ERROR_CODES.SERVICE_UNAVAILABLE) || httpStatus(error) === 503) {
    return {
      title: "Não conseguimos gerar o desafio agora.",
      body: `${NOTHING_STARTED} Tente de novo em alguns minutos.`,
    };
  }
  return { title: "Não foi possível gerar o desafio.", body: "Tente de novo em alguns minutos." };
}

const OPENS_AT = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

/** When a track's waiting period ends, in the reader's own time zone: `15/12/2026, 14:00`. */
export function formatOpensAt(opensAt: string): string {
  return OPENS_AT.format(new Date(opensAt));
}
