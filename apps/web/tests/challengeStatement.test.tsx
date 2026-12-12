// The challenge statement from synthetic fixtures: the scenario, the part's own statement and tables.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { ChallengeStatement } from "@/components/assessment/challengeStatement";
import type { ChallengePart } from "@/schemas/assessment";

const PART: ChallengePart = {
  number: 2,
  statement: "Liste os clientes <b>sem</b> pedidos.",
  starterCode: "SELECT 1;",
  tables: [
    {
      name: "orders",
      columns: [
        { name: "order_id", type: "INTEGER" },
        { name: "placed_on", type: "DATE" },
      ],
      previewRows: [
        ["1", "2026-01-31"],
        ["2", null],
      ],
    },
  ],
};

const text = (markup: string) => markup.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("ChallengeStatement", () => {
  it("shows the scenario, the part's number among the parts, its statement and its table", () => {
    const markup = renderToStaticMarkup(<ChallengeStatement scenario="Uma loja online." part={PART} partCount={2} />);
    const visible = text(markup);
    for (const piece of ["Cenário", "Uma loja online.", "Enunciado · Parte 2 de 2", "orders", "order_id", "INTEGER", "2026-01-31", "NULL", "Prévia (2 linhas)"]) {
      assert.ok(visible.includes(piece), piece);
    }
  });

  it("does not number a challenge with a single part", () => {
    const visible = text(renderToStaticMarkup(<ChallengeStatement scenario="S." part={PART} partCount={1} />));
    assert.ok(visible.includes("Enunciado"));
    assert.ok(!visible.includes("Parte 2"));
  });

  it("renders the statement as escaped text, never markup", () => {
    const markup = renderToStaticMarkup(<ChallengeStatement scenario="S." part={PART} partCount={2} />);
    assert.ok(markup.includes("&lt;b&gt;sem&lt;/b&gt;"));
    assert.ok(!markup.includes("<b>sem</b>"));
  });
});
