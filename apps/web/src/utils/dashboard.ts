import { ROUTES } from "@/constants/routes";
import type { DashboardCurrentAssessment, DashboardEndedStatus, OpenStatus } from "@/schemas/dashboard";

/** The four stages shown on the in-progress card, in order. */
export const DASHBOARD_STAGES = ["Desafio gerado", "Solução", "Entrevista", "Relatório"] as const;

/**
 * How many stages are done for each listed open status (main's statuses, BR-014): the challenge open (1), the solution submitted or the interview under way (2), the interview over and the
 * grade waiting for an AI (3). The stage after the done ones is the current one.
 */
const DONE_STAGES: Record<OpenStatus, number> = {
  in_progress: 1,
  submitted: 2,
  interviewing: 2,
  pending: 3,
};

export function doneStages(status: OpenStatus): number {
  return DONE_STAGES[status];
}

/**
 * Where "Retomar" goes: the page that serves the status. A pending assessment opens its result, where the
 * server tries the grading again (main's pending-grading rule).
 */
export function resumePath({ assessmentId, status }: DashboardCurrentAssessment): string {
  switch (status) {
    case "in_progress":
      return `${ROUTES.ASSESSMENT}/${assessmentId}`;
    case "submitted":
    case "interviewing":
      return `${ROUTES.ASSESSMENT}/${assessmentId}/interview`;
    case "pending":
      return `${ROUTES.RESULTS}/${assessmentId}`;
  }
}

/** One line under the track on the in-progress card, by status. */
export const OPEN_STATUS_NOTES: Record<OpenStatus, string> = {
  in_progress: "O desafio está aberto.",
  submitted: "Solução enviada. A entrevista é a próxima etapa.",
  interviewing: "A entrevista está em andamento.",
  pending: "Sua avaliação está sendo validada. Abra o resultado para ver se a nota já saiu.",
};

export const ENDED_STATUS_LABELS: Record<DashboardEndedStatus, string> = {
  passed: "Aprovado",
  not_passed: "Não aprovado",
  abandoned: "Abandonada",
};

/** "Olá, Ana" from the stored name: its first word, as typed. No name: no greeting by name. */
export function greeting(name: string | null | undefined): string {
  const first = name?.trim().split(/\s+/u)[0];
  return first ? `Olá, ${first}` : "Seu painel";
}

/** `2537` → `42:17`; an hour or more → `1:02:03`. Never negative. */
export function formatTimeLeft(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = String(total % 60).padStart(2, "0");
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${String(minutes).padStart(2, "0")}:${rest}`;
}

const OPENS_ON = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });

/** The day a track reopens, in the reader's time zone: `11/01/2027`. */
export function formatOpensOn(opensAt: string): string {
  return OPENS_ON.format(new Date(opensAt));
}
