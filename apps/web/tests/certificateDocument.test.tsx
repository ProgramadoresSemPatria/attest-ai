import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { CertificateDocument } from "@/components/certificate/certificateDocument";
import { CERTIFICATE_QR_CODE_LABEL } from "@/components/certificate/certificateQrCode";
import { PrintCertificateButton } from "@/components/certificate/printCertificateButton";
import { CERTIFICATE_DOCUMENT_COPY as COPY } from "@/constants/certificateDocument";
import type { CertificateSummary } from "@/schemas/certificateVerification";
import { SCORE_LABELS } from "@/utils/certificateSummary";
import { certificateVerificationUrl } from "@/utils/certificateVerification";

import { decodeSvg } from "./support/decodeQrSvg";

// Synthetic fixtures only.
const ID = "9f2c4e7a1b3d5f60718293a4b5c6d7e8f9012345678abcdef0123456789abcd0";
const ORIGIN = "https://attest.example";
const URL_FOR_ID = certificateVerificationUrl(ORIGIN, ID);

const SUMMARY: CertificateSummary = {
  candidateName: "Ana Souza",
  track: "data_engineer",
  issuedAt: "2026-12-08T14:03:07Z",
  technicalScore: 88,
  reasoningScore: 80,
  independenceScore: 76,
};

// What the issue answer, the database row or the report may carry next to the summary: never rendered.
const PRIVATE = {
  salt: "SENTINEL-SALT-3f9a",
  assessmentId: "SENTINEL-ASSESSMENT-7c21",
  formatVersion: "SENTINEL-FORMAT-v1",
  feedback: "SENTINEL-FEEDBACK-private",
  hiddenTests: "SENTINEL-HIDDEN-TESTS",
  providerResponse: "SENTINEL-PROVIDER-gemini",
  email: "sentinel@example.invalid",
};

function render(certificate: object = SUMMARY, props: { certificateId?: string; headingLevel?: 1 | 2 } = {}): string {
  return renderToStaticMarkup(
    <CertificateDocument
      certificateId={props.certificateId ?? ID}
      certificate={certificate as CertificateSummary}
      headingLevel={props.headingLevel}
    />,
  );
}

/** The visible text, tags removed and entities decoded, words joined by single spaces. */
function text(markup: string): string {
  return markup
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .split(/\s+/)
    .filter(Boolean)
    .join(" ");
}

describe("CertificateDocument", () => {
  const saved = { origin: process.env.PUBLIC_ORIGIN, tz: process.env.TZ };
  beforeEach(() => {
    process.env.PUBLIC_ORIGIN = ORIGIN;
  });
  afterEach(() => {
    for (const [key, value] of [["PUBLIC_ORIGIN", saved.origin], ["TZ", saved.tz]] as const) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });

  it("shows the identity, the six summary fields, the identifier and the link, in that order", () => {
    assert.equal(
      text(render()),
      [
        "attest.ai",
        COPY.title,
        "Ana Souza",
        COPY.statement,
        `${COPY.track} Data Engineer`,
        `${COPY.issuedAt} 08/12/2026 (UTC)`,
        `${COPY.scores} (de 0 a 100)`,
        "Competência técnica 88 de 100",
        "Raciocínio 80 de 100",
        "Independence Score 76 de 100",
        COPY.verification,
        COPY.howToVerify,
        `${COPY.identifier} ${ID}`,
        COPY.limits,
        CERTIFICATE_QR_CODE_LABEL,
        URL_FOR_ID,
      ].join(" "),
    );
  });

  it("draws a QR Code that decodes to exactly the verification URL, and links to it", () => {
    const markup = render();
    assert.equal(decodeSvg(markup), URL_FOR_ID);
    assert.match(markup, new RegExp(`<a href="${URL_FOR_ID}"[^>]*>${URL_FOR_ID}</a>`));
    assert.equal(markup.match(/<a /g)?.length, 1, "one link, to the verification page only");
  });

  it("never renders what the object carries beyond the six fields", () => {
    const markup = render({ ...SUMMARY, ...PRIVATE });
    for (const value of Object.values(PRIVATE)) assert.ok(!markup.includes(value), value);
    assert.equal(markup, render(SUMMARY));
  });

  it("contains the full identifier only in the identifier, the QR Code and its link", () => {
    const visible = text(render());
    assert.equal(visible.split(ID).length - 1, 2, "the identifier and the link text");
  });

  for (const [name, why] of [
    ["مريم الحسيني", "right to left"],
    ["مريم Silva 2", "mixed, starting right to left"],
    ["Zoë Ñúñez-Łukasz 李小龍", "accents and CJK"],
    ["𝓐na 👩🏽‍💻 Souza", "astral characters and a ZWJ sequence"],
    ["A".repeat(120), "120 code points, the longest allowed"],
  ] as const) {
    it(`keeps the name exact and isolated in <bdi> (${why})`, () => {
      const markup = render({ ...SUMMARY, candidateName: name });
      assert.match(markup, new RegExp(`<p class="[^"]*font-serif[^"]*" translate="no"><bdi>${name}</bdi></p>`, "u"));
      assert.equal(markup.match(/<bdi>/g)?.length, 1);
    });
  }

  it("escapes markup in the name instead of rendering it", () => {
    const markup = render({ ...SUMMARY, candidateName: '<img src=x onerror="alert(1)">' });
    assert.ok(!markup.includes("<img"));
    assert.match(markup, /<bdi>&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;<\/bdi>/);
  });

  it("draws 0 and 100 at the bar's ends, with the number as text", () => {
    const markup = render({ ...SUMMARY, technicalScore: 0, reasoningScore: 100, independenceScore: 50 });
    assert.deepEqual(
      [...markup.matchAll(/style="width:([^"]+)"/g)].map(([, width]) => width),
      ["0%", "100%", "50%"],
    );
    assert.match(text(markup), /Competência técnica 0 de 100 Raciocínio 100 de 100 Independence Score 50 de 100/);
  });

  it("keeps the bars out of the accessibility tree and labels every score", () => {
    const markup = render();
    assert.equal(markup.match(/<span aria-hidden="true"/g)?.length, 3);
    for (const { label } of SCORE_LABELS) assert.match(markup, new RegExp(`<dt[^>]*>${label}</dt>`));
  });

  for (const [field, value] of [
    ["technicalScore", 101],
    ["reasoningScore", -1],
    ["independenceScore", 50.5],
    ["technicalScore", "88"],
    ["track", "devops_engineer"],
    ["candidateName", "   "],
    ["candidateName", ""],
    ["issuedAt", "2026-12-08"],
    ["issuedAt", "2026-12-08T14:03:07+03:00"],
  ] as const) {
    it(`renders nothing for ${field}=${JSON.stringify(value)}`, () => {
      assert.throws(() => render({ ...SUMMARY, [field]: value }), /outside the BR-009 contract/);
    });
  }

  it("renders nothing when any field is missing", () => {
    for (const missing of Object.keys(SUMMARY)) {
      const partial = Object.fromEntries(Object.entries(SUMMARY).filter(([key]) => key !== missing));
      assert.throws(() => render(partial), /outside the BR-009 contract/, missing);
    }
  });

  it("shows the issue date in UTC whatever the server's time zone", () => {
    process.env.TZ = "Pacific/Kiritimati";
    const late = text(render({ ...SUMMARY, issuedAt: "2026-12-31T23:59:59Z" }));
    process.env.TZ = "Pacific/Pago_Pago";
    const early = text(render({ ...SUMMARY, issuedAt: "2026-01-01T00:00:00Z" }));
    assert.match(late, /Emitido em 31\/12\/2026 \(UTC\)/);
    assert.match(early, /Emitido em 01\/01\/2026 \(UTC\)/);
    assert.match(render(), /<time dateTime="2026-12-08T14:03:07Z">08\/12\/2026<\/time>/);
  });

  it("names every track by its English label, never translated", () => {
    for (const [track, label] of [
      ["data_engineer", "Data Engineer"],
      ["ai_engineer", "AI Engineer"],
      ["full_stack_engineer", "Full Stack Engineer"],
    ] as const) {
      assert.match(render({ ...SUMMARY, track }), new RegExp(`<dd class="[^"]*" translate="no">${label}</dd>`));
    }
  });

  it("is an article labelled by its own heading, h2 with h3 sections by default", () => {
    const markup = render();
    const [, labelledBy] = /<article data-slot="certificate-document" aria-labelledby="([^"]+)"/.exec(markup) ?? [];
    assert.ok(labelledBy);
    assert.match(markup, new RegExp(`<h2 id="${labelledBy}"[^>]*>${COPY.title}</h2>`));
    assert.deepEqual(markup.match(/<h\d/g), ["<h2", "<h3", "<h3"]);
  });

  it("takes h1 with h2 sections when it is the page's main content", () => {
    assert.deepEqual(render(SUMMARY, { headingLevel: 1 }).match(/<h\d/g), ["<h1", "<h2", "<h2"]);
  });

  it("refuses a malformed id before drawing anything", () => {
    for (const certificateId of [ID.toUpperCase(), ID.slice(1), ` ${ID}`, `${ID}/x`, ""]) {
      assert.throws(() => render(SUMMARY, { certificateId }), /64 lowercase hex/);
    }
  });

  it("refuses to render without PUBLIC_ORIGIN, rather than a QR Code that points nowhere", () => {
    delete process.env.PUBLIC_ORIGIN;
    assert.throws(() => render(), /PUBLIC_ORIGIN is missing or invalid/);
  });

  it("prints dark on white: the sheet re-maps its colour tokens in a print stylesheet", () => {
    const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8");
    const [, block] = /@media print\s*{\s*\[data-slot="certificate-document"\]\s*{([^}]+)}/.exec(css) ?? [];
    assert.ok(block, "a print block scoped to the sheet");
    for (const token of ["--card: #ffffff", "--card-foreground: #15181e", "--foreground: #15181e", "--muted-foreground:"]) {
      assert.ok(block.includes(token), token);
    }
    assert.match(block, /print-color-adjust: exact/);
  });
});

describe("PrintCertificateButton", () => {
  it("is a plain button, hidden on paper", () => {
    const markup = renderToStaticMarkup(<PrintCertificateButton />);
    assert.match(markup, /^<button[^>]*type="button"/);
    assert.match(markup, /class="[^"]*print:hidden/);
    assert.equal(text(markup), COPY.print);
  });
});
