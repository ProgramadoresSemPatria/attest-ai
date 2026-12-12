import type { Report, ReportFeedback } from "@/schemas/assessment";

/**
 * Sample report until FastAPI serves one (docs/frontend-plan.md, "Sample data for mockups"). The first
 * GRADING_MS after an assessment is first asked about read as "generating"; then the id's last character
 * picks the outcome, so every state can be tried: 0 not passed, 1 pending, 2 passed with the certificate not
 * issued yet, anything else passed. Kept in this server's memory: it resets on restart and is not shared
 * between instances.
 */
const GRADING_MS = 3_000;
const RETRY_WAIT_DAYS = 7;
const SAMPLE_CERTIFICATE_ID = "9f2c4e1a7b3d5f6081a2c3e4d5b6a7f8091e2d3c4b5a69788f7e6d5c4b3a2918";

const SAMPLE_FEEDBACK: ReportFeedback = {
  strengths:
    "Você usou função de janela para numerar os pedidos de cada cliente e explicou bem por que escolheu ROW_NUMBER em vez de RANK.",
  mistakes:
    "O filtro de valor foi aplicado antes da numeração, então o segundo pedido de alguns clientes foi contado errado.",
  improvements:
    "Antes de enviar, confira o resultado com um caso de empate e com um cliente que tem um único pedido.",
  recommendations:
    "Estude a ordem lógica de execução de uma consulta (FROM, WHERE, janelas, SELECT) e a diferença entre filtrar antes e depois de uma janela.",
};

const firstSeenBySession = new Map<string, number>();

export function sampleReport(sessionId: string): Report {
  const now = Date.now();
  const firstSeen = firstSeenBySession.get(sessionId) ?? now;
  firstSeenBySession.set(sessionId, firstSeen);

  if (now - firstSeen < GRADING_MS) return { status: "generating", track: "data_engineer" };

  const outcome = sessionId.at(-1);
  if (outcome === "1") return { status: "pending", track: "data_engineer" };

  const finishedAt = new Date(firstSeen).toISOString();
  if (outcome === "0") {
    return {
      status: "not_passed",
      track: "data_engineer",
      finishedAt,
      finalScore: 58,
      scores: { technical: 52, reasoning: 61, independence: 70 },
      feedback: SAMPLE_FEEDBACK,
      missingCriterion: "A competência técnica ficou abaixo do mínimo para certificar.",
      retryAvailableAt: new Date(firstSeen + RETRY_WAIT_DAYS * 86_400_000).toISOString(),
    };
  }
  return {
    status: "passed",
    track: "data_engineer",
    finishedAt,
    finalScore: 82,
    scores: { technical: 88, reasoning: 80, independence: 76 },
    feedback: SAMPLE_FEEDBACK,
    certificate: outcome === "2" ? null : { id: SAMPLE_CERTIFICATE_ID, verificationUrl: null },
  };
}
