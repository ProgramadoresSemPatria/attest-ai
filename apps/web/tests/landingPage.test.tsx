import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { LandingPage } from "@/components/landing/landingPage";

// Rendered with no tRPC or query provider: the landing must not depend on the session or on the API.
const markup = renderToStaticMarkup(<LandingPage />);

describe("LandingPage", () => {
  it("links only to pages that exist: home, login, privacy and sign-up", () => {
    const hrefs = new Set([...markup.matchAll(/href="([^"]+)"/g)].map(([, href]) => href));
    assert.deepEqual([...hrefs].sort(), ["/", "/login", "/privacy", "/signup"]);
  });

  it("states the BR-005 rule: no AI assistants, web search or other tabs, only the assessment's documentation", () => {
    assert.match(markup, /sem assistentes de IA, busca na web ou outras abas: só a documentação aberta dentro da prova/);
    assert.doesNotMatch(markup, /busca na web são permitidas/);
  });

  it("shows the three tracks with what each challenge is written in (BR-001)", () => {
    for (const [track, kind] of [["Data Engineer", "SQL"], ["AI Engineer", "Python"], ["Full Stack Engineer", "TypeScript"]]) {
      assert.match(markup, new RegExp(`${track}</h3><p[^>]*>Desafio em ${kind}`), track);
    }
    assert.doesNotMatch(markup, /Em breve/);
  });

  it("has one h1 and says the code and its question are an example", () => {
    assert.equal(markup.match(/<h1/g)?.length, 1);
    assert.match(markup, /<figcaption[^>]*>Exemplo/);
  });

  it("tells recruiters the public page shows the certificate without scores (BR-009)", () => {
    assert.match(markup, /As notas ficam apenas no relatório do candidato/);
    assert.doesNotMatch(markup, /mostra nome, trilha, data, as três notas/);
  });
});
