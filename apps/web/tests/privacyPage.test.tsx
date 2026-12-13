import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { PrivacyPolicyView } from "@/components/privacy/privacyPolicyView";

// Rendered with no tRPC or query provider: /privacy must open with no session and with the API down.
const markup = renderToStaticMarkup(<PrivacyPolicyView />);
const text = markup.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("PrivacyPolicyView", () => {
  it("has one h1 and links internally only to home, login and sign-up", () => {
    assert.equal(markup.match(/<h1/g)?.length, 1);
    assert.match(text, /Política de privacidade/);

    const internalHrefs = new Set(
      [...markup.matchAll(/href="(\/[^"]*)"/g)].map(([, href]) => href),
    );
    assert.deepEqual([...internalHrefs].sort(), ["/", "/login", "/signup"]);
  });

  it("states what personal data is kept without exposing internal cookie names or credentials (BR-011, BR-012, BR-016)", () => {
    assert.match(text, /e-mail/);
    assert.match(text, /nunca fica acessível em texto aberto/);
    assert.match(text, /sem armazenar acesso à sua conta nesses serviços/);

    for (const internalDetail of ["attest_access", "attest_refresh", "attest_oauth", "credencial", "credenciais"]) {
      assert.ok(!text.toLowerCase().includes(internalDetail.toLowerCase()), internalDetail);
    }
  });

  it("explains challenge telemetry neutrally and what is never public on the verification page (BR-005, BR-009)", () => {
    assert.match(text, /telemetria/);
    assert.match(text, /não de onde veio o texto/);
    // The documentation sites and the editor's CDN are third parties the browser contacts directly.
    assert.match(text, /página oficial do DuckDB, do Python ou do TypeScript/);
    assert.match(text, /não bloqueia o envio nem reprova ninguém por conta própria/);
    assert.match(text, /não aparecer em mecanismos de busca/);
    assert.match(text, /jamais exibe seu e-mail, suas notas, seu código, as execuções, a telemetria, a entrevista ou o feedback/);
  });

  it("explains session cookies and browser drafts in plain language and avoids forbidden CONTEXT.md terms", () => {
    assert.match(text, /Não usamos cookies de publicidade/);
    assert.match(text, /cookies essenciais de sessão/);
    assert.match(text, /apagado assim que sua solução é enviada/);
    // Running a part sends its code to the server before the submission (BR-019).
    assert.match(text, /só sai do navegador quando você executa uma parte ou entrega a solução/);

    for (const forbidden of ["anti-cola", "proctoring", "OTP"]) {
      assert.ok(!text.toLowerCase().includes(forbidden.toLowerCase()), forbidden);
    }
  });

  it("warns that the contact repository is public, so a data request carries no personal data", () => {
    assert.match(text, /O repositório é público: ao abrir a solicitação, não inclua seu e-mail, seu nome/);
  });

  it("states why the camera is requested and that video is never recorded, photographed, sent or stored (BR-021)", () => {
    assert.match(text, /câmera/i);
    assert.match(text, /sem áudio/i);
    assert.match(text, /nunca é gravada/i);
    assert.match(text, /enviada/i);
  });
});
