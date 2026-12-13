import type { CandidateNameRule } from "@/schemas/candidateName";
import type { NotEligibleReason } from "@/schemas/certificateIssue";

/** What to fix, per rule FastAPI names for a refused name. Never repeats the name. */
export const NAME_RULE_MESSAGES: Record<CandidateNameRule, string> = {
  type: "Informe seu nome como texto.",
  length: "O nome deve ter de 1 a 120 caracteres.",
  encoding: "O nome tem um caractere inválido. Digite-o de novo.",
  control_character: "Remova quebras de linha, tabulações e outros caracteres invisíveis do nome.",
  normalization:
    "O nome tem acentos escritos de um jeito que não podemos guardar. Digite-o de novo, sem colar.",
  character: "Remova do nome caracteres invisíveis, de formatação ou que não são letras reconhecidas.",
  joiner: "Remova os caracteres invisíveis de junção do nome.",
  leading_mark: "O nome não pode começar com um acento solto.",
  spacing: "Tire os espaços do começo e do fim do nome, e os espaços repetidos entre as palavras.",
};

/** Why the assessment cannot be certified yet, as FastAPI decided it. */
export const NOT_ELIGIBLE_MESSAGES: Record<NotEligibleReason, string> = {
  not_finished: "A avaliação ainda não terminou.",
  not_passed: "A avaliação terminou sem aprovação, então não gera certificado.",
  interview_not_finished: "A entrevista desta avaliação ainda não terminou.",
  report_missing: "O relatório desta avaliação ainda não está pronto. Tente de novo em alguns minutos.",
};

export const ISSUE_MESSAGES = {
  issued: "Seu certificado foi emitido.",
  existing: "Este é o certificado já emitido para esta avaliação.",
  not_found: "Avaliação não encontrada.",
  name_required: "Informe seu nome na conta antes de pedir o certificado.",
  name_not_certifiable: "O nome salvo na sua conta não pode aparecer no certificado. Salve seu nome de novo.",
} as const;
