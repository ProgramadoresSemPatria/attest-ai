import type { Interview, InterviewQuestion } from "@/schemas/assessment";

/**
 * Sample interview until FastAPI serves one (docs/frontend-plan.md, "Sample data for mockups"): fictional
 * questions about the sample challenge. How many each assessment answered is kept in this server's memory, so
 * it resets on restart and is not shared between instances: enough for a demo, nothing more.
 */
const SAMPLE_QUESTIONS: InterviewQuestion[] = [
  {
    number: 1,
    quotedCode: "ROW_NUMBER() OVER (PARTITION BY id_cliente ORDER BY data)",
    text: "Por que ROW_NUMBER() e não RANK() nesta linha? O que mudaria se dois pedidos tivessem a mesma data?",
  },
  {
    number: 2,
    quotedCode: "WHERE valor > 500 AND data >= DATE '2026-01-01'",
    text: "Por que filtrar o valor antes de numerar os pedidos, e não depois? O resultado seria o mesmo?",
  },
  {
    number: 3,
    quotedCode: "JOIN clientes c ON c.id_cliente = p.id_cliente",
    text: "Um cliente sem nenhum pedido acima de R$ 500 aparece no resultado? É isso que o enunciado pede?",
  },
];

const answeredBySession = new Map<string, number>();

export function sampleInterview(sessionId: string): Interview {
  const next = SAMPLE_QUESTIONS[answeredBySession.get(sessionId) ?? 0];
  return next
    ? { status: "question", track: "data_engineer", question: next }
    : { status: "finished", track: "data_engineer" };
}

export function answerSampleQuestion(sessionId: string): Interview {
  answeredBySession.set(sessionId, (answeredBySession.get(sessionId) ?? 0) + 1);
  return sampleInterview(sessionId);
}