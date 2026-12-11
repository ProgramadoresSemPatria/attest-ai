/**
 * pt-BR copy of the certificate sheet the candidate keeps, prints or saves as PDF. States only what an issued
 * certificate implies (a passed assessment, BR-006) and what verification checks: record integrity, never
 * authenticity, accreditation or identity (ADR 0004, D-10).
 */
export const CERTIFICATE_DOCUMENT_COPY = {
  title: "Certificado de avaliação técnica",
  statement: "concluiu com aprovação a avaliação técnica do attest.ai.",
  track: "Trilha",
  issuedAt: "Emitido em",
  scores: "Pontuações",
  verification: "Verificação",
  identifier: "Identificador",
  howToVerify:
    "Para conferir este certificado, abra o link ou aponte a câmera para o QR Code. A página pública do attest.ai mostra se o registro guardado confere com este identificador.",
  limits:
    "A verificação confirma que o registro não foi alterado desde a emissão. Não é uma assinatura digital e não comprova a identidade de quem apresenta o certificado.",
  print: "Imprimir ou salvar em PDF",
} as const;
