import type { ChallengeAssessment, ChallengeTable } from "@/schemas/assessment";

/**
 * Sample data until FastAPI serves a challenge (docs/frontend-plan.md, "Sample data for mockups"): a Data
 * Engineer challenge in two parts, as the API splits one (BR-002). Fictional: never present it as a real
 * challenge. The deadline is fixed when the server starts, so a reload does not reset the timer.
 */
const SAMPLE_DEADLINE = new Date(Date.now() + 60 * 60 * 1000).toISOString();

const ORDERS: ChallengeTable = {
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
};

const CUSTOMERS: ChallengeTable = {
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
};

const ITEMS: ChallengeTable = {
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
};

export const SAMPLE_CHALLENGE: Omit<ChallengeAssessment, "id"> = {
  track: "data_engineer",
  status: "in_progress",
  deadline: SAMPLE_DEADLINE,
  scenario: "Uma rede de lojas de móveis quer entender os pedidos de 2026 dos seus clientes.",
  parts: [
    {
      number: 1,
      statement:
        "Para cada cliente, encontre o primeiro pedido acima de R$ 500 em 2026. Devolva o nome do cliente, " +
        "a cidade, o id do pedido, a data e o valor, ordenado pela data do pedido.",
      starterCode: "SELECT *\nFROM pedidos;\n",
      tables: [ORDERS, CUSTOMERS],
    },
    {
      number: 2,
      statement:
        "Para cada produto, some a quantidade vendida em pedidos de 2026. Devolva o produto e o total, do " +
        "mais vendido para o menos vendido; em caso de empate, pelo nome do produto.",
      starterCode: "SELECT *\nFROM itens;\n",
      tables: [ORDERS, ITEMS],
    },
  ],
};
