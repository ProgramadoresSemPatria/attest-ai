/**
 * pt-BR copy of the certificate sheet the candidate keeps, prints or saves as PDF. States only what an issued
 * certificate implies (a passed assessment, BR-006) and what verification checks: record integrity, never
 * authenticity, accreditation or identity (ADR 0004, D-10).
 */
export const CERTIFICATE_DOCUMENT_COPY = {
  title: "Certificado de avaliação técnica",
  introduction: "Certificamos que",
  statement: "concluiu com aprovação a avaliação técnica para a trilha de",
  issuedAt: "Emitido em",
  verification: "Verificação",
  identifier: "Identificador",
  howToVerify:
    "Abra o link ou leia o QR Code. Compare o nome, a trilha, a data e o identificador com o registro no attest.ai.",
  limits:
    "A verificação confirma que o registro não foi alterado desde a emissão. Não é uma assinatura digital e não comprova a identidade de quem apresenta o certificado.",
  print: "Imprimir ou salvar em PDF",
} as const;
