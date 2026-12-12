// The confirmation's warning about parts FastAPI will count unanswered (blank, or still the starter code).
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { unansweredWarning } from "@/utils/challengeSubmission";

describe("unansweredWarning", () => {
  it("says nothing when every part has an answer", () => {
    assert.equal(unansweredWarning([], 3), null);
  });

  it("names one unanswered part", () => {
    assert.equal(
      unansweredWarning([2], 3),
      "A parte 2 está sem resposta e conta como não respondida: nenhum teste oculto passa e a entrevista não pergunta sobre ela.",
    );
  });

  it("names several unanswered parts in order", () => {
    assert.equal(
      unansweredWarning([1, 3], 3),
      "As partes 1 e 3 estão sem resposta e contam como não respondidas: nenhum teste oculto passa e a entrevista não pergunta sobre elas.",
    );
  });

  it("says the assessment ends not passed when no part has an answer", () => {
    assert.equal(
      unansweredWarning([1, 2], 2),
      "Nenhuma parte tem resposta: a avaliação termina como não aprovada, sem entrevista.",
    );
  });
});
