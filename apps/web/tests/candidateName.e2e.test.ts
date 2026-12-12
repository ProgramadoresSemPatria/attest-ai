// The candidate's name and certificate issue end to end: headless Chrome → `next start` (the end-to-end
// build) → BFF → FastAPI → a disposable PostgreSQL database and Redis. Driven by
// `apps/api/tests/test_candidate_name_e2e.py`, which seeds synthetic accounts, starts every server behind
// relays it can cut, and passes the fixture as JSON in `ATTEST_E2E_NAME`; skipped when that variable is unset,
// as in a plain `pnpm test`. Test names and output never hold a name, an e-mail or the password.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";

import { NAME_RULE_MESSAGES } from "@/constants/certificateIssue";
import { ERROR_MESSAGES, FIELD_ERRORS } from "@/constants/errorCodes";
import type { CandidateNameRule } from "@/schemas/candidateName";

import { Chrome, type Page } from "./support/chrome";

interface Fixture {
  web: string;
  chrome: string;
  /** `POST <control>/<postgres|redis|api>/<down|up>` cuts or restores that service. */
  control: string;
  password: string;
  accounts: { ana: string; bea: string; legacy: string };
  names: { ana: string; bea: string; legacyStored: string; legacyFixed: string };
}

const raw = process.env.ATTEST_E2E_NAME;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

const ASSESSMENT_ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const NAME_INPUT = "#candidate-name";

describe("candidate name and issue, browser to database", { skip: fixture ? false : "ATTEST_E2E_NAME is not set" }, () => {
  const f = fixture as Fixture;
  const formUrl = () => `${f.web}/e2e/candidateName`;
  const browsers: Chrome[] = [];
  let saveRequests = 0;
  let ana: Page;
  let bea: Page;

  async function browser(): Promise<Page> {
    const chrome = await Chrome.launch(f.chrome);
    browsers.push(chrome);
    chrome.on("Network.requestWillBeSent", (params) => {
      if ((params.request as { url: string }).url.includes("/api/trpc/account.saveCandidateName")) saveRequests++;
    });
    return chrome.newPage();
  }

  async function service(name: "postgres" | "redis" | "api", action: "down" | "up") {
    const response = await fetch(`${f.control}/${name}/${action}`, { method: "POST" });
    assert.equal(response.status, 204);
  }

  async function typeInto(page: Page, selector: string, text: string) {
    await page.evaluate(
      `(() => { const el = document.querySelector(${JSON.stringify(selector)}); el.focus(); el.select(); document.execCommand("delete"); })()`,
    );
    if (text) await page.send("Input.insertText", { text });
  }

  async function login(page: Page, email: string) {
    await page.visit(`${f.web}/login`);
    await page.waitUntil(`!!document.querySelector("#login-email")`, "the login form");
    await typeInto(page, "#login-email", email);
    await typeInto(page, "#login-password", f.password);
    await page.evaluate(`document.querySelector("form button[type=submit]").click()`);
    await page.waitUntil(`location.pathname !== "/login"`, "leaving /login after logging in");
  }

  /** Opens the form and returns the name it shows once FastAPI's answer arrived. */
  async function openForm(page: Page): Promise<string> {
    await page.visit(formUrl());
    await page.waitUntil(`!!document.querySelector(${JSON.stringify(NAME_INPUT)})`, "the name form");
    return fieldValue(page);
  }

  const fieldValue = (page: Page) => page.evaluate<string>(`document.querySelector(${JSON.stringify(NAME_INPUT)}).value`);
  const submit = (page: Page) => page.evaluate(`document.querySelector("main form button[type=submit]").click()`);
  const waitForText = (page: Page, text: string, what: string) =>
    page.waitUntil(`document.body.innerText.includes(${JSON.stringify(text)})`, what);

  async function sessionCookies(page: Page): Promise<Record<string, string>> {
    const { cookies } = (await page.send("Network.getAllCookies")) as {
      cookies: Array<{ name: string; value: string; domain: string }>;
    };
    return Object.fromEntries(cookies.filter((c) => c.domain === "127.0.0.1").map((c) => [c.name, c.value]));
  }

  async function saveAndConfirm(page: Page, name: string) {
    await typeInto(page, NAME_INPUT, name);
    const before = await page.evaluate<number>(`document.querySelectorAll("[data-sonner-toast]").length`);
    await submit(page);
    await page.waitUntil(
      `document.querySelectorAll("[data-sonner-toast]").length > ${before} && document.body.innerText.includes("Nome salvo.")`,
      "the saved toast",
    );
  }

  function anonymous(page: Page, path: string, body?: object): Promise<{ status: number; text: string }> {
    const init = body
      ? `{ method: "POST", headers: { "content-type": "application/json" }, body: ${JSON.stringify(JSON.stringify(body))} }`
      : "{}";
    return page.evaluate(
      `fetch(${JSON.stringify(path)}, { credentials: "omit", ...${init} }).then(async (r) => ({ status: r.status, text: await r.text() }))`,
    );
  }

  before(async () => {
    ana = await browser();
    bea = await browser();
  });

  after(async () => {
    for (const chrome of browsers) await chrome.close();
  });

  it("logs in through the real login form and sets both session cookies", async () => {
    await login(ana, f.accounts.ana);
    const jar = await sessionCookies(ana);
    assert.ok(jar.attest_access && jar.attest_refresh);
  });

  it("shows an account without a name as an empty field", async () => {
    assert.equal(await openForm(ana), "");
  });

  it("refuses an empty and an over-long name in the browser, without calling the BFF", async () => {
    saveRequests = 0;
    await typeInto(ana, NAME_INPUT, "");
    await submit(ana);
    await waitForText(ana, FIELD_ERRORS.NAME_REQUIRED, "the required message");
    await typeInto(ana, NAME_INPUT, "a".repeat(121));
    await submit(ana);
    await waitForText(ana, FIELD_ERRORS.NAME_TOO_LONG, "the too-long message");
    assert.equal(saveRequests, 0);
  });

  for (const [what, name, rule] of [
    ["a leading space", " Ana Exemplo", "spacing"],
    ["a double space", "Ana  Exemplo", "spacing"],
    ["a trailing space", "Ana Exemplo ", "spacing"],
    ["a leading combining mark", "́Ana", "leading_mark"],
    ["a decomposed accent", "José", "normalization"],
    ["a zero-width space", "Ana​Exemplo", "character"],
  ] as const satisfies ReadonlyArray<readonly [string, string, CandidateNameRule]>) {
    it(`shows FastAPI's ${rule} rule for ${what}, with the name kept as typed`, async () => {
      saveRequests = 0;
      await typeInto(ana, NAME_INPUT, name);
      await submit(ana);
      await waitForText(ana, NAME_RULE_MESSAGES[rule], `the ${rule} message`);
      assert.equal(saveRequests, 1, "FastAPI decided, through the BFF");
      assert.equal(await fieldValue(ana), name);
    });
  }

  it("saves a valid name and reads it back exactly after a reload", async () => {
    await saveAndConfirm(ana, f.names.ana);
    assert.equal(await openForm(ana), f.names.ana);
  });

  it("keeps each account to its own name", async () => {
    await login(bea, f.accounts.bea);
    assert.equal(await openForm(bea), "", "the second account does not see the first one's name");
    await saveAndConfirm(bea, f.names.bea);
    assert.equal(await openForm(bea), f.names.bea);
    assert.equal(await openForm(ana), f.names.ana, "the first account still sees its own");
  });

  it("refuses the name procedures without a session and answers no name", async () => {
    const read = await anonymous(ana, "/api/trpc/account.getCandidateName");
    const write = await anonymous(ana, "/api/trpc/account.saveCandidateName", { name: "Intruso" });
    assert.equal(read.status, 401);
    assert.equal(write.status, 401);
    for (const { text } of [read, write]) assert.ok(!text.includes(f.names.ana) && !text.includes(f.names.bea));
  });

  it("renews an expired access token with the refresh token, which rotates", async () => {
    const before = await sessionCookies(ana);
    await ana.send("Network.deleteCookies", { name: "attest_access", url: f.web });
    assert.equal(await openForm(ana), f.names.ana);
    const after = await sessionCookies(ana);
    assert.ok(after.attest_access, "a new access token");
    assert.notEqual(after.attest_refresh, before.attest_refresh, "a new refresh token");
  });

  it("shows a stored name that breaks a rule as stored, refuses it, and saves the fix", async () => {
    const legacy = await browser();
    await login(legacy, f.accounts.legacy);
    assert.equal(await openForm(legacy), f.names.legacyStored);
    await submit(legacy);
    await waitForText(legacy, NAME_RULE_MESSAGES.spacing, "the spacing message");
    await saveAndConfirm(legacy, f.names.legacyFixed);
    assert.equal(await openForm(legacy), f.names.legacyFixed);
  });

  it("answers an assessment the account does not have as not found: a refusal, never a certificate", async () => {
    // Issue reads the stored assessments now; this id names none, so FastAPI answers 404 (BR-008).
    await ana.evaluate(`document.querySelector("#issue").click()`);
    await ana.waitUntil(`document.querySelector("#issue-state").innerText.startsWith("outcome:")`, "the issue outcome");
    assert.equal(await ana.evaluate<string>(`document.querySelector("#issue-state").innerText`), "outcome:not_found");
    const withoutSession = await anonymous(ana, "/api/trpc/certificate.issueCertificate", { assessmentId: ASSESSMENT_ID });
    assert.equal(withoutSession.status, 401);
  });

  it("reads the name with Redis down while the access token is valid", async () => {
    await service("redis", "down");
    try {
      assert.equal(await openForm(ana), f.names.ana);
    } finally {
      await service("redis", "up");
    }
  });

  it("lets no session in when the refresh fails with Redis down", async () => {
    await service("redis", "down");
    try {
      await bea.send("Network.deleteCookies", { name: "attest_access", url: f.web });
      assert.equal(await openForm(bea), "");
      assert.ok(!(await bea.evaluate<string>("document.body.innerText")).includes(f.names.bea));
    } finally {
      await service("redis", "up");
    }
  });

  it("shows a save as failed with PostgreSQL down, never as saved", async () => {
    await service("postgres", "down");
    try {
      // The form is still open from the step before, loaded while the database was up.
      assert.equal(await ana.evaluate<boolean>(`!!document.querySelector("main form [role=alert]")`), false);
      await typeInto(ana, NAME_INPUT, "Ana Outra");
      const toasts = await ana.evaluate<number>(`document.querySelectorAll("[data-sonner-toast]").length`);
      await submit(ana);
      await ana.waitUntil(`!!document.querySelector("main form [role=alert]")`, "an error under the form");
      assert.equal(await ana.evaluate<number>(`document.querySelectorAll("[data-sonner-toast]").length`), toasts);
    } finally {
      await service("postgres", "up");
    }
  });

  it("shows FastAPI unreachable as unavailable", async () => {
    await service("api", "down");
    try {
      await typeInto(ana, NAME_INPUT, "Ana Outra");
      await submit(ana);
      await waitForText(ana, ERROR_MESSAGES.SERVICE_UNAVAILABLE, "the unavailable message");
    } finally {
      await service("api", "up");
    }
  });
});
