/** pt-BR copy of the public verification page (docs/frontend-plan.md). Integrity, never authenticity (D-10). */
export const VERIFICATION_COPY = {
  valid: {
    title: "Certificado válido",
    integrity:
      "O attest.ai recalculou o identificador deste certificado a partir do registro que guarda, e ele confere com o deste link.",
    limits:
      "Isso confirma que o registro corresponde ao link. Não é uma assinatura digital e não comprova a identidade de quem compartilhou o link.",
  },
  invalid: {
    title: "Certificado inválido",
    description:
      "O registro guardado para este link não confere com o identificador dele. Por isso, nenhum dado do certificado é mostrado.",
  },
  not_found: {
    title: "Certificado não encontrado",
    description: "Ele pode ter sido removido ou o link está incorreto.",
  },
  unavailable: {
    title: "Não foi possível verificar agora",
    description: "Tente de novo em alguns minutos.",
    retry: "Tentar de novo",
  },
} as const;

/** The id of the page's only <h1>, which labels its <main>. */
export const VERIFICATION_TITLE_ID = "certificate-verification-title";
