import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { CertificateVerificationResult, type VerifyCertificate } from "@/components/certificate/certificateVerificationResult";
import { CertificateVerificationSkeleton } from "@/components/certificate/certificateVerificationSkeleton";
import { CertificateVerificationView } from "@/components/certificate/certificateVerificationView";
import { VERIFICATION_COPY } from "@/constants/certificateVerification";
import { ROUTES } from "@/constants/routes";
import type {
  CertificateSummary,
  CertificateVerificationResult as VerificationResult,
} from "@/schemas/certificateVerification";
import { formatIssueDate, toViewResult } from "@/utils/certificateSummary";
import { certificateVerificationUrl } from "@/utils/certificateVerification";

import { at } from "./support/at";

const ID = "0123456789abcdef".repeat(4);
const ORIGIN = "https://attest.example";

const SUMMARY: CertificateSummary = {
  candidateName: "Ana Souza",
  track: "data_engineer",
  issuedAt: "2026-12-08T14:03:07Z",
};

// Values that must never reach the page, whatever the BFF or the API sends next to the summary.
const PRIVATE = {
  salt: "SENTINEL-SALT-3f9a",
  assessmentId: "SENTINEL-ASSESSMENT-7c21",
  certificateHash: "SENTINEL-HASH-11aa",
  feedback: "SENTINEL-FEEDBACK-private",
  hiddenTests: "SENTINEL-HIDDEN-TESTS",
  providerResponse: "SENTINEL-PROVIDER-gemini",
  formatVersion: "SENTINEL-FORMAT-v1",
  technicalScore: 88,
  reasoningScore: 80,
  independenceScore: 76,
};

function view(result: VerificationResult, retryHref?: string): string {
  return renderToStaticMarkup(
    <CertificateVerificationView result={result} certificateId={ID} origin={ORIGIN} retryHref={retryHref} />,
  );
}

/** A `verify` that breaks the BFF's contract, as a wrong or future `verify` could: the page must not trust it. */
function offContract(answer: unknown): VerifyCertificate {
  return async () => answer as VerificationResult;
}

async function page(certificateId: string, verify: VerifyCertificate): Promise<string> {
  return renderToStaticMarkup(await CertificateVerificationResult({ certificateId, verify, origin: ORIGIN }));
}

/** The visible text, tags removed and entities left as React wrote them. */
function text(markup: string): string {
  return markup.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
}

function assertNoCertificateData(markup: string) {
  for (const value of [SUMMARY.candidateName, "Data Engineer", "08/12/2026", "Competência técnica", "88", "<bdi"]) {
    assert.ok(!markup.includes(value), `no certificate data (${value})`);
  }
}

function assertNoPrivateData(markup: string) {
  for (const value of Object.values(PRIVATE)) assert.ok(!markup.includes(String(value)), `no private value (${String(value)})`);
  assert.ok(!markup.includes("SENTINEL"), "no sentinel at all");
}

describe("valid certificate", () => {
  const markup = view({ status: "valid", certificate: SUMMARY });

  it("shows the valid status, name, track, issue date, identifier and QR Code with no scores (BR-009)", () => {
    const visible = text(markup);
    assert.match(visible, /Certificado válido/);
    assert.match(visible, /Ana Souza/);
    assert.match(visible, /trilha de Data Engineer/);
    assert.match(visible, /Emitido em 08\/12\/2026 \(UTC\)/);
    assert.match(visible, new RegExp(`Identificador ${ID}`));
    assert.match(markup, /data-slot="certificate-document"/);
    for (const forbidden of ["Competência técnica", "Raciocínio", "Independence Score", "Pontuações"]) {
      assert.ok(!visible.includes(forbidden), forbidden);
    }
  });

  it("renders the certificate sheet model with valid status, identifier and QR Code and leaks no score in HTML (BR-009)", () => {
    const withScores = {
      ...SUMMARY,
      technicalScore: 88,
      reasoningScore: 80,
      independenceScore: 76,
      finalScore: 82,
    } as unknown as CertificateSummary;
    const html = renderToStaticMarkup(
      <CertificateVerificationView
        result={{ status: "valid", certificate: withScores }}
        certificateId={ID}
        origin="https://attest.example"
      />,
    );
    const visible = text(html);
    assert.match(visible, /Certificado válido/);
    assert.match(visible, /Ana Souza/);
    assert.match(visible, /trilha de Data Engineer/);
    assert.match(visible, /Emitido em 08\/12\/2026/);
    assert.match(visible, new RegExp(ID));
    assert.match(html, /data-slot="certificate-document"/);
    assert.match(html, /<svg\b[^>]*role="img"/);
    for (const forbidden of ["Competência técnica", "Raciocínio", "Independence Score", "Pontuações", "88", "80", "76", "82"]) {
      assert.ok(!html.includes(forbidden), `score leaked in public HTML: ${forbidden}`);
    }
  });

  it("keeps the full UTC timestamp machine-readable", () => {
    assert.match(markup, /<time datetime="2026-12-08T14:03:07Z">08\/12\/2026<\/time>/i);
  });

  it("labels every track by name", () => {
    const labels = { data_engineer: "Data Engineer", ai_engineer: "AI Engineer", full_stack_engineer: "Full Stack Engineer" };
    for (const [track, label] of Object.entries(labels)) {
      const rendered = view({ status: "valid", certificate: { ...SUMMARY, track: track as CertificateSummary["track"] } });
      assert.match(text(rendered), new RegExp(`trilha de ${label}`));
    }
  });

  it("describes record integrity checked by attest.ai, and its limits, never authenticity", () => {
    const visible = text(markup);
    assert.ok(visible.includes(VERIFICATION_COPY.valid.integrity));
    assert.ok(visible.includes(VERIFICATION_COPY.valid.limits));
    assert.match(visible, /Não é uma assinatura digital/);
    assert.match(visible, /não comprova a identidade/);
    for (const claim of [/autêntic/i, /autenticidade/i, /garant/i, /blockchain/i, /não foi alterado/i, /comprova que/i, /assinado/i]) {
      assert.doesNotMatch(visible, claim);
    }
  });
});

describe("candidate name", () => {
  it("is isolated with <bdi> and never translated", () => {
    assert.match(view({ status: "valid", certificate: SUMMARY }), /<p class="[^"]*certificate-name[^"]*" translate="no"><bdi>Ana Souza<\/bdi><\/p>/);
  });

  it("keeps right-to-left and mixed names, and bidi controls, inside the isolate", () => {
    for (const candidateName of ["مريم الحسن", "דוד כהן Jr.", "Ana ‮azuos‬", "⁧Ana⁩ Souza"]) {
      const markup = view({ status: "valid", certificate: { ...SUMMARY, candidateName } });
      assert.ok(markup.includes(`<bdi>${candidateName}</bdi>`), candidateName);
      // The text after the name is still in its own element, in order: the name cannot reorder it.
      assert.ok(markup.indexOf("</bdi>") < markup.indexOf("trilha de"));
    }
  });

  it("is text, never markup", () => {
    const markup = view({ status: "valid", certificate: { ...SUMMARY, candidateName: '<img src=x onerror="alert(1)">' } });
    assert.ok(!markup.includes("<img"));
    assert.ok(markup.includes("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"));
  });
});

describe("states without a certificate", () => {
  const cases = [
    ["invalid", VERIFICATION_COPY.invalid.title, VERIFICATION_COPY.invalid.description],
    ["not_found", VERIFICATION_COPY.not_found.title, VERIFICATION_COPY.not_found.description],
    ["unavailable", VERIFICATION_COPY.unavailable.title, VERIFICATION_COPY.unavailable.description],
  ] as const;

  for (const [status, title, description] of cases) {
    it(`${status}: shows its title and description and no certificate data`, () => {
      const markup = view({ status });
      assert.match(markup, new RegExp(`<h1[^>]*>.*${title}</h1>`));
      assert.ok(text(markup).includes(description));
      assertNoCertificateData(markup);
      assert.doesNotMatch(text(markup), /Certificado válido/);
    });
  }

  it("unavailable offers a retry as a full page load of the same path", () => {
    const href = `${ROUTES.VERIFY_CERTIFICATE}/${ID}`;
    assert.match(view({ status: "unavailable" }, href), new RegExp(`<a href="${href}"[^>]*>Tentar de novo</a>`));
    assert.doesNotMatch(view({ status: "invalid" }, href), /Tentar de novo/);
  });

  it("not found uses the plan's wording", () => {
    assert.match(text(view({ status: "not_found" })), /Certificado não encontrado Ele pode ter sido removido ou o link está incorreto\./);
  });
});

describe("accessibility", () => {
  const all: VerificationResult[] = [
    { status: "valid", certificate: SUMMARY },
    { status: "invalid" },
    { status: "not_found" },
    { status: "unavailable" },
  ];

  it("every state has one <main> labelled by its only <h1>, and decorative icons are hidden", () => {
    for (const result of [...all.map((r) => view(r)), renderToStaticMarkup(<CertificateVerificationSkeleton />)]) {
      assert.equal(result.match(/<main/g)?.length, 1);
      assert.equal(result.match(/<h1/g)?.length, 1);
      const labelledBy = /<main aria-labelledby="([^"]+)"/.exec(result)?.[1];
      assert.ok(labelledBy && result.includes(`<h1 id="${labelledBy}"`), "main is labelled by the h1");
      // Every SVG is either a decorative icon (aria-hidden="true") or the labelled QR Code image (role="img").
      for (const svg of result.match(/<svg[^>]*>/g) ?? []) {
        assert.match(svg, /aria-hidden="true"|role="img"/);
      }
    }
  });

  it("the valid state lists facts and identifier as description lists with no scores", () => {
    const markup = view(at(all, 0));
    assert.equal(markup.match(/<dl/g)?.length, 2);
    assert.equal(markup.match(/<dt/g)?.length, 3);
    assert.equal(markup.match(/<dd/g)?.length, 3);
    // A <dl> holds only <dt>/<dd> groups wrapped in <div>: nothing else sits between them.
    for (const dl of markup.match(/<dl[^>]*>.*?<\/dl>/g) ?? []) {
      assert.doesNotMatch(dl.replace(/<dd.*?<\/dd>/g, ""), /<(?!\/?(dl|dt|div)\b)[a-z]/);
    }
  });

  it("the loading state announces itself and shows no status, name or score", () => {
    const markup = renderToStaticMarkup(<CertificateVerificationSkeleton />);
    assert.match(markup, /role="status"/);
    assertNoCertificateData(markup);
    assert.doesNotMatch(markup, /válido|inválido|não encontrado/i);
  });

  it("wraps long names cleanly on the certificate sheet", () => {
    const name = "W".repeat(120);
    const markup = view({ status: "valid", certificate: { ...SUMMARY, candidateName: name } });
    assert.ok(markup.includes(`<bdi>${name}</bdi>`));
    assert.match(markup, /class="certificate-recipient" data-length="long"/);
    const css = readFileSync(new URL("../src/app/certificate.css", import.meta.url), "utf8");
    assert.match(css, /\.certificate-sheet\s*\{[^}]*max-width: 65rem/);
    assert.match(css, /\.certificate-name,\s*\.certificate-track\s*\{[^}]*overflow-wrap: anywhere/);
  });
});

describe("CertificateVerificationResult (with an injected verify)", () => {
  it("passes the id exactly as received and shows a valid summary", async () => {
    const seen: string[] = [];
    const markup = await page(ID, async (id) => {
      seen.push(id);
      return { status: "valid", certificate: SUMMARY };
    });
    assert.deepEqual(seen, [ID]);
    assert.match(text(markup), /Certificado válido Certificado de avaliação técnica Certificamos que Ana Souza/);
  });

  it("maps each agreed status to its state", async () => {
    for (const status of ["invalid", "not_found", "unavailable"] as const) {
      const markup = await page(ID, async () => ({ status }));
      assert.ok(text(markup).includes(VERIFICATION_COPY[status].title), status);
    }
  });

  it("never calls verify for a malformed id, and shows not found without normalizing it", async () => {
    const malformed = [ID.toUpperCase(), ID.slice(1), `${ID} `, ` ${ID}`, `${ID}0`, `${ID.slice(0, 63)}g`, encodeURIComponent(`${ID}/`), ""];
    for (const id of malformed) {
      let called = false;
      const markup = await page(id, async () => {
        called = true;
        return { status: "valid", certificate: SUMMARY };
      });
      assert.equal(called, false, JSON.stringify(id));
      assert.ok(text(markup).includes(VERIFICATION_COPY.not_found.title));
      assertNoCertificateData(markup);
    }
  });

  it("fails closed when verify throws, and shows nothing of the error", async () => {
    const markup = await page(ID, async () => {
      throw new Error(`SENTINEL database down at ${PRIVATE.providerResponse}`);
    });
    assert.ok(text(markup).includes(VERIFICATION_COPY.unavailable.title));
    assertNoPrivateData(markup);
    assertNoCertificateData(markup);
  });

  it("drops every field outside the three public ones (including scores, BR-009)", async () => {
    const markup = await page(ID, offContract({ status: "valid", ...PRIVATE, certificate: { ...SUMMARY, ...PRIVATE } }));
    assert.match(text(markup), /Certificado válido/);
    assertNoPrivateData(markup);
    for (const status of ["invalid", "not_found", "unavailable"]) {
      const other = await page(ID, offContract({ status, ...PRIVATE, certificate: SUMMARY }));
      assertNoPrivateData(other);
      assertNoCertificateData(other);
    }
  });

  it("shows unavailable, never a certificate, for an answer outside the contract", async () => {
    const broken: unknown[] = [
      null,
      undefined,
      "valid",
      {},
      { status: "VALID", certificate: SUMMARY },
      { status: "valid" },
      { status: "valid", certificate: null },
      { status: "valid", certificate: { ...SUMMARY, candidateName: "" } },
      { status: "valid", certificate: { ...SUMMARY, candidateName: "   " } },
      { status: "valid", certificate: { ...SUMMARY, candidateName: 42 } },
      { status: "valid", certificate: { ...SUMMARY, track: "Data Engineer" } },
      { status: "valid", certificate: { ...SUMMARY, track: "toString" } },
      { status: "valid", certificate: { ...SUMMARY, issuedAt: "08/12/2026" } },
      { status: "valid", certificate: { ...SUMMARY, issuedAt: "2026-12-08T14:03:07" } },
      { status: "valid", certificate: { ...SUMMARY, issuedAt: "2026-13-45T14:03:07Z" } },
    ];
    for (const answer of broken) {
      assert.deepEqual(toViewResult(answer), { status: "unavailable" }, JSON.stringify(answer));
      const markup = await page(ID, offContract(answer));
      assert.doesNotMatch(text(markup), /Certificado válido/);
    }
  });

  it("the retry link is this page's own path", async () => {
    const markup = await page(ID, async () => ({ status: "unavailable" }));
    assert.match(markup, new RegExp(`href="/verify/${ID}"`));
  });
});

describe("compatibility with QR Code links", () => {
  it("the page answers for the id a QR Code encodes, unchanged", async () => {
    const url = new URL(certificateVerificationUrl("https://attest.example", ID));
    const prefix = `${ROUTES.VERIFY_CERTIFICATE}/`;
    assert.ok(url.pathname.startsWith(prefix));
    const routeParam = url.pathname.slice(prefix.length);
    assert.equal(routeParam, ID);
    let seen: string | undefined;
    await page(routeParam, async (id) => {
      seen = id;
      return { status: "not_found" };
    });
    assert.equal(seen, ID);
  });
});

describe("formatIssueDate", () => {
  it("formats the UTC calendar date, not the server's or the reader's", () => {
    assert.equal(formatIssueDate("2026-12-08T00:00:00Z"), "08/12/2026");
    assert.equal(formatIssueDate("2026-12-08T23:59:59Z"), "08/12/2026");
  });

  it("refuses a value that is not a UTC timestamp", () => {
    for (const value of ["", "2026-12-08", "2026-12-08T14:03:07", "2026-12-08T14:03:07.5Z", "2026-12-09T01:00:00+03:00", "2026-02-30T00:00:00Z", "not a date"]) {
      assert.throws(() => formatIssueDate(value), value);
    }
  });
});
