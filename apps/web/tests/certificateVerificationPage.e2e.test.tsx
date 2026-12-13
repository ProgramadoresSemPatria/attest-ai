// The public verification page end to end: headless Chrome → `next start` (production build) → BFF → a
// recording proxy → FastAPI → a disposable PostgreSQL database. Driven by
// `apps/api/tests/test_certificate_verification_e2e.py`, which seeds synthetic certificates, starts every
// server and passes the fixture as JSON in `ATTEST_E2E`; skipped when that variable is unset, as in a plain
// `pnpm test`. Test names never hold an identifier: it is a bearer link.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { after, before, describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { CertificateQrCode } from "@/components/certificate/certificateQrCode";

import { at } from "./support/at";
import { Chrome, type Page } from "./support/chrome";
import { decodeSvg } from "./support/decodeQrSvg";

interface Certificate {
  label: string;
  id: string;
  name: string;
  track: string;
  date: string;
  issuedAt: string;
  scores: [number, number, number];
}

interface Fixture {
  web: string;
  upstream: string;
  chrome: string;
  valid: Certificate[];
  tampered: { id: string; name: string };
  removable: Certificate;
  removeCommand: [string, ...string[]];
  unknown: string;
  /** Stored values that are not public (salts, assessment ids, the record format): never in HTML or RSC. */
  privateValues: string[];
}

interface UpstreamRequest {
  method: string;
  path: string;
  headers: Record<string, string>;
}

interface Snapshot {
  h1: string[];
  name: string | null;
  dd: string[];
  dateTime: string | null;
  robots: string | null;
  injected: number;
  skeleton: boolean;
  retry: string | null;
}

/** A page load, then the same URL as a client navigation's RSC request. */
const DOCUMENT_AND_RSC: Array<Record<string, string>> = [{}, { RSC: "1" }];

/** An RSC request needs Next's `_rsc` cache-busting parameter: without it Next answers 307 to add it. */
function withRsc(target: string, headers: Record<string, string>): string {
  return headers.RSC ? `${target}?_rsc` : target;
}

const raw = process.env.ATTEST_E2E;
const fixture = raw ? (JSON.parse(raw) as Fixture) : null;

const TITLES = {
  valid: "Certificado válido",
  invalid: "Certificado inválido",
  notFound: "Certificado não encontrado",
  unavailable: "Não foi possível verificar agora",
  loading: "Verificando certificado",
};

const SNAPSHOT = `(() => ({
  h1: [...document.querySelectorAll("h1")].map((h) => h.textContent),
  name: document.querySelector("main bdi")?.textContent ?? null,
  dd: [...document.querySelectorAll("main dd")].map((d) => d.textContent),
  dateTime: document.querySelector("main time")?.getAttribute("datetime") ?? null,
  robots: document.querySelector('meta[name="robots"]')?.getAttribute("content") ?? null,
  injected: document.querySelectorAll("main img, main script, main iframe").length,
  skeleton: Boolean(document.querySelector('main [role="status"]')),
  retry: document.querySelector("main a")?.getAttribute("href") ?? null,
}))()`;

describe("public certificate verification, browser to database", { skip: fixture ? false : "ATTEST_E2E is not set" }, () => {
  const f = fixture as Fixture;
  let chrome: Chrome;
  let page: Page;

  const path = (id: string) => `/verify/${id}`;
  const url = (id: string) => `${f.web}${path(id)}`;

  async function upstream(mode: "pass" | "down" | "garbage", delay = 0): Promise<void> {
    await fetch(`${f.upstream}/__live/mode?mode=${mode}&delay=${delay}`);
  }
  async function resetRequests(): Promise<void> {
    await fetch(`${f.upstream}/__live/reset`);
  }
  async function certificateRequests(): Promise<UpstreamRequest[]> {
    const all = (await (await fetch(`${f.upstream}/__live/requests`)).json()) as UpstreamRequest[];
    return all.filter((request) => request.path.startsWith("/api/v1/certificate/"));
  }
  /** The page once the answer replaced the skeleton (React may reveal it a moment after the load event). */
  async function snapshot(): Promise<Snapshot> {
    await page.waitUntil(`!document.querySelector('main [role="status"]')`, "the answer to replace the skeleton");
    return page.evaluate<Snapshot>(SNAPSHOT);
  }
  async function get(target: string, headers: Record<string, string> = {}) {
    const response = await fetch(`${f.web}${withRsc(target, headers)}`, { headers, redirect: "manual" });
    return { status: response.status, headers: response.headers, body: await response.text() };
  }

  function assertNoStoreNoIndex(headers: Record<string, string> | Headers): void {
    const read = (name: string) => (headers instanceof Headers ? headers.get(name) : headers[name]) ?? "";
    assert.match(read("cache-control"), /no-store/, "Cache-Control has no-store");
    assert.match(read("x-robots-tag"), /noindex/, "X-Robots-Tag has noindex");
  }

  function assertValid(view: Snapshot, certificate: Certificate): void {
    assert.deepEqual(view.h1, [TITLES.valid]);
    assert.equal(view.name, certificate.name, "the name, exactly as stored");
    assert.deepEqual(view.dd, [certificate.track, `${certificate.date} (UTC)`, certificate.id]);
    assert.equal(view.dateTime, certificate.issuedAt);
    assert.equal(view.robots, "noindex, nofollow");
    assert.equal(view.injected, 0, "nothing in the name became markup");
    assert.equal(view.skeleton, false);
  }

  before(async () => {
    chrome = await Chrome.launch(f.chrome);
    page = await chrome.newPage();
    await upstream("pass");
  });

  after(async () => {
    await chrome?.close();
  });

  for (const certificate of fixture?.valid ?? []) {
    it(`renders a valid certificate: ${certificate.label}`, async () => {
      await resetRequests();
      const response = await page.visit(url(certificate.id));

      assert.equal(response.status, 200);
      assertNoStoreNoIndex(response.headers);
      assertValid(await snapshot(), certificate);
      const requests = await certificateRequests();
      assert.equal(requests.length, 1, "one API lookup per visit");
      assert.equal(at(requests, 0).path, `/api/v1/certificate/${certificate.id}`);
    });
  }

  it("renders an invalid certificate with no record data", async () => {
    const response = await page.visit(url(f.tampered.id));

    assert.equal(response.status, 200);
    assertNoStoreNoIndex(response.headers);
    const view = await snapshot();
    assert.deepEqual(view.h1, [TITLES.invalid]);
    assert.equal(view.name, null);
    assert.deepEqual(view.dd, []);
    for (const body of [(await get(path(f.tampered.id))).body, (await get(path(f.tampered.id), { RSC: "1" })).body]) {
      assert.ok(!body.includes(f.tampered.name), "the stored name of an invalid certificate is never sent");
    }
  });

  it("renders an unknown certificate as not found (provisional: 200 with noindex)", async () => {
    const response = await page.visit(url(f.unknown));

    // PROVISIONAL, not a decision: the open PRD decision on unknown or removed ids.
    assert.equal(response.status, 200);
    assertNoStoreNoIndex(response.headers);
    const view = await snapshot();
    assert.deepEqual(view.h1, [TITLES.notFound]);
    assert.equal(view.robots, "noindex, nofollow");
  });

  it("answers 404 to malformed ids before rendering, and never asks the API", async () => {
    const id = at(f.valid, 0).id;
    const malformed = [id.toUpperCase(), id.slice(1), `${id}0`, `${id.slice(1)}g`, `%20${id}`, `${id}%0A`, `${id}/extra`, "x"];
    await resetRequests();

    const bodies = new Set<string>();
    for (const candidate of malformed) {
      for (const headers of DOCUMENT_AND_RSC) {
        const answer = await get(path(candidate), headers);
        assert.equal(answer.status, 404);
        assertNoStoreNoIndex(answer.headers);
        bodies.add(answer.body);
      }
    }
    assert.equal(bodies.size, 1, "one fixed 404 page whatever the id: it never echoes it");
    assert.ok(!bodies.has(id) && !at([...bodies], 0).toLowerCase().includes(id.slice(1, 63)));
    const response = await page.visit(url(id.toUpperCase()));
    assert.equal(response.status, 404);
    assert.deepEqual(await certificateRequests(), [], "no malformed id reached the API");
  });

  it("shows unavailable when the API drops the connection, and the retry link verifies again", async () => {
    const certificate = at(f.valid, 0);
    await upstream("down");
    try {
      const response = await page.visit(url(certificate.id));
      assert.equal(response.status, 200);
      assertNoStoreNoIndex(response.headers);
      const view = await snapshot();
      assert.deepEqual(view.h1, [TITLES.unavailable]);
      assert.equal(view.name, null);
      assert.equal(view.retry, path(certificate.id));
    } finally {
      await upstream("pass");
    }

    // The retry link is a plain `<a href>` (a full page load): following its href is what a click does.
    const retry = (await snapshot()).retry as string;
    await page.visit(`${f.web}${retry}`);
    assertValid(await snapshot(), certificate);
  });

  it("shows unavailable when the API answers something malformed, never a certificate", async () => {
    await upstream("garbage");
    try {
      await page.visit(url(at(f.valid, 0).id));
      const view = await snapshot();
      assert.deepEqual(view.h1, [TITLES.unavailable]);
      assert.equal(view.name, null);
    } finally {
      await upstream("pass");
    }
  });

  it("streams the loading skeleton first while the API is slow", async () => {
    const certificate = at(f.valid, 0);
    await upstream("pass", 2);
    try {
      const { response, loaded } = await page.start(url(certificate.id));
      assert.equal(response.status, 200);
      await page.waitUntil(`Boolean(document.querySelector('main [role="status"]'))`, "the skeleton");
      const early = await page.evaluate<Snapshot>(SNAPSHOT);
      assert.equal(early.skeleton, true);
      assert.deepEqual(early.h1, [TITLES.loading]);
      assert.equal(early.name, null, "no answer before the server has one");
      await loaded;
      assertValid(await snapshot(), certificate);

      // The first HTML bytes on the wire are the skeleton, without the name.
      const stream = await fetch(url(certificate.id));
      const reader = (stream.body as ReadableStream<Uint8Array>).getReader();
      const first = new TextDecoder().decode((await reader.read()).value);
      await reader.cancel();
      assert.ok(first.includes("Verificando certificado"), "the first chunk holds the skeleton");
      assert.ok(!first.includes(certificate.name), "the first chunk holds no answer");
    } finally {
      await upstream("pass");
    }
  });

  it("shows a certificate removed between two visits as not found, with nothing stale", async () => {
    const certificate = f.removable;
    await resetRequests();
    assertValid((await page.visit(url(certificate.id)), await snapshot()), certificate);

    const [command, ...args] = f.removeCommand;
    execFileSync(command, args, { stdio: "inherit" });

    const response = await page.visit(url(certificate.id));
    // PROVISIONAL, not a decision: BR-009 asks for 404 after removal; see the open PRD decision.
    assert.equal(response.status, 200);
    const view = await snapshot();
    assert.deepEqual(view.h1, [TITLES.notFound]);
    assert.equal(view.name, null);
    for (const body of [(await get(path(certificate.id))).body, (await get(path(certificate.id), { RSC: "1" })).body]) {
      assert.ok(!body.includes(certificate.name), "no trace of the removed certificate");
    }
    // Only this certificate's reads: a read the previous test started (a stream cancelled after its first
    // chunk) can reach the API after `resetRequests` on a slow machine, and is another certificate's.
    const all = await certificateRequests();
    const own = all.filter((request) => request.path === `/api/v1/certificate/${certificate.id}`);
    const seen = all.map((request) => `${request.path === `/api/v1/certificate/${certificate.id}` ? "own" : "other"}`);
    assert.equal(own.length, 4, `every read asked the API: two visits, HTML and RSC (saw ${seen.join(", ")})`);
  });

  it("stays anonymous for a visitor with session cookies", async () => {
    const certificate = at(f.valid, 0);
    for (const name of ["attest_access", "attest_refresh", "unrelated"]) await page.setCookie(f.web, name, `${name}-value`);
    await resetRequests();

    await page.visit(url(certificate.id));
    assertValid(await snapshot(), certificate);
    const session = "__Host-attest_access=a; __Secure-attest_refresh=r; attest_access=a2";
    const html = await get(path(certificate.id), { cookie: session, authorization: "Bearer forged" });
    assert.equal(html.status, 200);
    const proxied = await get(`/api/v1/certificate/${certificate.id}`, { cookie: session });
    assert.equal(proxied.status, 200);
    assert.equal(proxied.headers.get("cache-control"), "private, no-store");
    assert.deepEqual(proxied.headers.getSetCookie(), []);
    assert.equal((JSON.parse(proxied.body) as { status: string }).status, "valid");

    const requests = await certificateRequests();
    assert.equal(requests.length, 3);
    for (const request of requests) {
      assert.equal(request.headers.cookie, undefined, "no cookie reached the API");
      assert.equal(request.headers.authorization, undefined, "no authorization reached the API");
    }
  });

  it("sends no private certificate field or score in HTML or RSC (BR-009)", async () => {
    for (const certificate of f.valid) {
      for (const headers of DOCUMENT_AND_RSC) {
        const { status, body } = await get(path(certificate.id), headers);
        assert.equal(status, 200);
        assert.ok(body.includes(certificate.issuedAt), "the answer is in this body");
        for (const value of [
          ...f.privateValues,
          "assessmentId",
          "assessment_id",
          '"salt"',
          "technicalScore",
          "reasoningScore",
          "independenceScore",
          "finalScore",
          "Competência técnica",
          "Raciocínio",
          "Independence Score",
        ]) {
          assert.ok(!body.includes(value), `a private value (${value}) reached the ${headers.RSC ? "RSC" : "HTML"} response`);
        }
      }
    }
  });

  it("decodes the certificate QR Code to a link that opens the valid certificate", async () => {
    const certificate = at(f.valid, 0);
    process.env.PUBLIC_ORIGIN = f.web;
    const decoded = decodeSvg(renderToStaticMarkup(<CertificateQrCode certificateId={certificate.id} />));
    assert.equal(decoded, url(certificate.id));

    const response = await page.visit(decoded as string);
    assert.equal(response.status, 200);
    assertValid(await snapshot(), certificate);
  });
});
