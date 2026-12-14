import type { TRPC_ERROR_CODE_KEY } from "@trpc/server/rpc";

/**
 * Every error code the system can answer with: FastAPI's codes first, then the ones this web server
 * (the BFF) produces when FastAPI cannot be reached or answers something unexpected.
 */
export const ERROR_CODES = {
  INVALID_CREDENTIALS: "INVALID_CREDENTIALS",
  EMAIL_NOT_VERIFIED: "EMAIL_NOT_VERIFIED",
  UNAUTHENTICATED: "UNAUTHENTICATED",
  CURRENT_PASSWORD_INCORRECT: "CURRENT_PASSWORD_INCORRECT",
  INVALID_CODE: "INVALID_CODE",
  WEAK_PASSWORD: "WEAK_PASSWORD",
  TOO_MANY_ATTEMPTS: "TOO_MANY_ATTEMPTS",
  SERVICE_UNAVAILABLE: "SERVICE_UNAVAILABLE",
  VALIDATION_ERROR: "VALIDATION_ERROR",
  FORBIDDEN_ORIGIN: "FORBIDDEN_ORIGIN",
  NOT_FOUND: "NOT_FOUND",
  METHOD_NOT_ALLOWED: "METHOD_NOT_ALLOWED",
  INTERNAL_ERROR: "INTERNAL_ERROR",
  PROVIDER_DISABLED: "PROVIDER_DISABLED",
  PROVIDER_EMAIL_NOT_VERIFIED: "PROVIDER_EMAIL_NOT_VERIFIED",
  PROVIDER_ALREADY_LINKED: "PROVIDER_ALREADY_LINKED",
  PROVIDER_LOGIN_FAILED: "PROVIDER_LOGIN_FAILED",
  INTERVIEW_OVER: "INTERVIEW_OVER",
  ASSESSMENT_STEP_CONFLICT: "ASSESSMENT_STEP_CONFLICT",
  CERTIFICATE_NOT_ELIGIBLE: "CERTIFICATE_NOT_ELIGIBLE",
  CANDIDATE_NAME_REQUIRED: "CANDIDATE_NAME_REQUIRED",
  INVALID_CANDIDATE_NAME: "INVALID_CANDIDATE_NAME",
  CANDIDATE_NAME_NOT_CERTIFIABLE: "CANDIDATE_NAME_NOT_CERTIFIABLE",
  CHALLENGE_TRACK_UNAVAILABLE: "CHALLENGE_TRACK_UNAVAILABLE",
  ASSESSMENT_IN_PROGRESS: "ASSESSMENT_IN_PROGRESS",
  ASSESSMENT_WAITING_PERIOD: "ASSESSMENT_WAITING_PERIOD",
  ASSESSMENT_FINISHED: "ASSESSMENT_FINISHED",
  UPSTREAM_ERROR: "UPSTREAM_ERROR",
  UPSTREAM_TIMEOUT: "UPSTREAM_TIMEOUT",
  BAD_UPSTREAM_RESPONSE: "BAD_UPSTREAM_RESPONSE",
  PAYLOAD_TOO_LARGE: "PAYLOAD_TOO_LARGE",
} as const;

export type ErrorCode = (typeof ERROR_CODES)[keyof typeof ERROR_CODES];

export const GENERIC_ERROR_MESSAGE = "Não foi possível concluir. Tente de novo.";

const TOO_MANY = "Muitas tentativas. Aguarde alguns minutos e tente de novo.";
const UNAVAILABLE = "Serviço indisponível no momento. Nada foi alterado; tente de novo em alguns minutos.";
const CHECK_FIELDS = "Confira os campos e tente de novo.";

/** One pt-BR message per code; a code without a message fails the type check. */
export const ERROR_MESSAGES: Record<ErrorCode, string> = {
  INVALID_CREDENTIALS: "E-mail ou senha incorretos.",
  EMAIL_NOT_VERIFIED: "Seu e-mail ainda não foi confirmado.",
  UNAUTHENTICATED: "Sua sessão terminou. Entre de novo.",
  CURRENT_PASSWORD_INCORRECT: "A senha atual está incorreta.",
  INVALID_CODE: "Código inválido ou expirado. Confira o e-mail ou peça um novo código.",
  WEAK_PASSWORD: "A senha não atende aos requisitos.",
  TOO_MANY_ATTEMPTS: TOO_MANY,
  SERVICE_UNAVAILABLE: UNAVAILABLE,
  VALIDATION_ERROR: CHECK_FIELDS,
  FORBIDDEN_ORIGIN: "Pedido recusado por segurança. Recarregue a página e tente de novo.",
  NOT_FOUND: "Não encontramos o que você pediu.",
  METHOD_NOT_ALLOWED: GENERIC_ERROR_MESSAGE,
  INTERNAL_ERROR: GENERIC_ERROR_MESSAGE,
  PROVIDER_DISABLED: "Essa forma de entrar não está disponível.",
  PROVIDER_EMAIL_NOT_VERIFIED:
    "Seu e-mail nesse provedor não está verificado. Verifique-o lá e tente de novo.",
  PROVIDER_ALREADY_LINKED: "Essa conta do provedor já está vinculada a outra conta.",
  PROVIDER_LOGIN_FAILED: "Não foi possível entrar pelo provedor. Tente de novo.",
  INTERVIEW_OVER: "A entrevista terminou: nenhuma outra resposta é aceita.",
  ASSESSMENT_STEP_CONFLICT: "A avaliação não está nesta etapa. Recarregue a página e tente de novo.",
  CERTIFICATE_NOT_ELIGIBLE: "Esta avaliação ainda não pode gerar certificado: ela precisa terminar aprovada, com o relatório pronto.",
  CANDIDATE_NAME_REQUIRED: "Informe seu nome na conta antes de pedir o certificado.",
  INVALID_CANDIDATE_NAME: "Esse nome não pode aparecer no certificado. Revise espaços e caracteres e tente de novo.",
  CANDIDATE_NAME_NOT_CERTIFIABLE: "O nome salvo na sua conta não pode aparecer no certificado. Salve seu nome de novo e tente outra vez.",
  CHALLENGE_TRACK_UNAVAILABLE: "Essa trilha ainda não tem desafio disponível.",
  ASSESSMENT_IN_PROGRESS: "Você já tem uma avaliação em andamento.",
  ASSESSMENT_WAITING_PERIOD: "Essa trilha ainda não está aberta para você. Aguarde o prazo de espera.",
  ASSESSMENT_FINISHED: "Essa avaliação já terminou.",
  UPSTREAM_ERROR: GENERIC_ERROR_MESSAGE,
  UPSTREAM_TIMEOUT: "O serviço demorou para responder. Tente de novo em alguns minutos.",
  BAD_UPSTREAM_RESPONSE: GENERIC_ERROR_MESSAGE,
  PAYLOAD_TOO_LARGE: "O envio é grande demais.",
};

/** By tRPC code, for errors that never reached FastAPI (input validation, rate limit, outage). */
export const TRPC_ERROR_MESSAGES: Partial<Record<TRPC_ERROR_CODE_KEY, string>> = {
  TOO_MANY_REQUESTS: TOO_MANY,
  SERVICE_UNAVAILABLE: UNAVAILABLE,
  BAD_REQUEST: CHECK_FIELDS,
  UNPROCESSABLE_CONTENT: CHECK_FIELDS,
};

/** Inline messages of the form fields, used by the form schemas. */
export const FIELD_ERRORS = {
  EMAIL_INVALID: "Informe um e-mail válido.",
  PASSWORD_REQUIRED: "Informe a senha.",
  PASSWORD_TOO_LONG: "A senha deve ter no máximo 128 caracteres.",
  PASSWORD_WEAK: "A senha não atende aos requisitos.",
  CODE_INVALID: "Digite os 6 dígitos do código.",
  NAME_REQUIRED: "Informe seu nome.",
  NAME_TOO_LONG: "O nome deve ter no máximo 120 caracteres.",
} as const;
