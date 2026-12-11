import type { ChallengeAssessment } from "@/schemas/assessment";

/**
 * Sample data until FastAPI serves a challenge (docs/frontend-plan.md, "Sample data for mockups").
 * Fictional: never present it as a real challenge. The deadline is fixed when the server starts, so a
 * reload does not reset the timer.
 */
const SAMPLE_DEADLINE = new Date(Date.now() + 60 * 60 * 1000).toISOString();

export const SAMPLE_CHALLENGE: Omit<ChallengeAssessment, "id"> = {
  track: "data_engineer",
  status: "in_progress",
  deadline: SAMPLE_DEADLINE,
  statement:
    "Uma rede de lojas quer saber, para cada cliente, qual foi o primeiro pedido acima de R$ 500 em 2026. " +
    "Escreva uma consulta que devolva o nome do cliente, a cidade, o id do pedido, a data e o valor, " +
    "ordenada pela data do pedido.",
  tables: [
    {
      name: "pedidos",
      columns: [
        { name: "id_pedido", type: "INTEGER" },
        { name: "id_cliente", type: "INTEGER" },
        { name: "data", type: "DATE" },
        { name: "valor", type: "DECIMAL(10,2)" },
      ],
      previewRows: [
        [101, 1, "2026-01-04", 320.0],
        [102, 1, "2026-02-11", 780.5],
        [103, 2, "2026-01-19", 515.0],
        [104, 3, "2026-03-02", 199.9],
        [105, 2, "2026-03-15", 1240.0],
      ],
    },
    {
      name: "clientes",
      columns: [
        { name: "id_cliente", type: "INTEGER" },
        { name: "nome", type: "VARCHAR" },
        { name: "cidade", type: "VARCHAR" },
      ],
      previewRows: [
        [1, "Ana Lima", "Recife"],
        [2, "Bruno Reis", "Curitiba"],
        [3, "Carla Dias", "Belém"],
      ],
    },
    {
      name: "itens",
      columns: [
        { name: "id_pedido", type: "INTEGER" },
        { name: "produto", type: "VARCHAR" },
        { name: "quantidade", type: "INTEGER" },
      ],
      previewRows: [
        [101, "Cadeira", 2],
        [102, "Mesa", 1],
        [103, "Luminária", 3],
        [104, "Tapete", 1],
        [105, "Sofá", 1],
      ],
    },
  ],
};