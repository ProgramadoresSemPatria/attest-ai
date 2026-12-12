// The results page end to end: headless Chrome → `next start` (the production build) → BFF → FastAPI with
// scripted AI → a disposable PostgreSQL database and Redis. Driven by
// `apps/api/tests/test_assessment_results_e2e.py`, which seeds two synthetic accounts, takes one assessment
// through the interview and another to its first question, starts every server and passes the fixture as
// JSON in `ATTEST_E2E_RESULTS`; skipped when that variable is unset, as in a plain `pnpm test`. Test names
// and output never hold an e-mail or the password.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";

import { RESULTS_COPY as COPY } from "@/constants/assessmentResults";

import { Chrome, type Page } from "./support/chrome";

interface Fixture {
  web: string;
  /** A second `next start` whose FastAPI has no AI provider: its assessment routes answer 503. */
  unwiredWeb: string;
  chrome: string;
  /** `POST <control>/api/<down|up>` cuts or restores the scripted FastAPI behind the first web. */
  control: string;
  password: string;
  accounts: { owner: string; other: string };
  /** Interview finished; report and feedback not requested yet. */
  ownerAssessment: string;
  /** The other account's own assessment, its interview still open. */
  otherAssessment: string;
}

// React's props are on the form once it hydrated: a click then runs its handler, not a native submit.
const HYDRATED_FORM = `Object.keys(document.querySelector("form") ?? {}).some((key) => key.startsWith("__reactProps"))`;

/** Waits for a condition the test itself tracks (CDP events), with the same 20 s bound as the page waits. */
async function until(condition: () => boolean, what: string) {
  const deadline = Date.now() + 20_000;
  while (!condition()) {
    if (Date.now() > deadline) throw new Error(`timed out waiting for ${what}`);
    await sleep(20);
  }
}

const raw = process.env.ATTEST_E2E_RESULTS;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

// The scripted grading and feedback (`apps/api/tests/assessment_fakes.py`).
const SCORE = "70";
const STRENGTH = "The filter on paid orders is placed before the aggregation.";
const RECOMMENDATION = "Read about how aggregate functions treat NULL.";

describe("results page, browser to database", { skip: fixture ? false : "ATTEST_E2E_RESULTS is not set" }, () => {
  const f = fixture as Fixture;
  const browsers: Chrome[] = [];
  const calls = { report: 0, feedback: 0 };
  let owner: Page;
  let other: Page;
  let otherReportCalls = 0;

  async function browser(onRequest?: (url: string) => void): Promise<Page> {
    const chrome = await Chrome.launch(f.chrome);
    browsers.push(chrome);
    if (onRequest) chrome.on("Network.requestWillBeSent", (params) => onRequest((params.request as { url: string }).url));
    return chrome.newPage();
  }

  async function api(action: "down" | "up") {
    const response = await fetch(`${f.control}/api/${action}`, { method: "POST" });
    assert.equal(response.status, 204);
  }

  async function typeInto(page: Page, selector: string, text: string) {
    await page.evaluate(
      `(() => { const el = document.querySelector(${JSON.stringify(selector)}); el.focus(); el.select(); document.execCommand("delete"); })()`,
    );
    await page.send("Input.insertText", { text });
  }

  async function login(page: Page, email: string) {
    await page.visit(`${f.web}/login`);
    // Hydrated: React's props are on the form, so the click runs its handler instead of a native submit.
    await page.waitUntil(HYDRATED_FORM, "the hydrated login form");
    // The session check the page sends on mount must have answered first: a check sent before the login and
    // answered after it overwrites the new session with "no session" (the known race tested below).
    await page.waitUntil(
      `performance.getEntriesByType("resource").some((entry) => entry.name.includes("auth.getSession"))`,
      "the login page's own session check",
    );
    await typeInto(page, "#login-email", email);
    await typeInto(page, "#login-password", f.password);
    await page.evaluate(`document.querySelector("form button[type=submit]").click()`);
    try {
      await page.waitUntil(`location.pathname !== "/login"`, "leaving /login after logging in");
    } catch (error) {
      // What the form shows instead: its messages are generic, never an e-mail or a password.
      const shown = await page.evaluate<string>(
        `[...document.querySelectorAll("[role=alert], [data-sonner-toast], [aria-invalid=true]")].map((el) => el.innerText || el.id).join(" | ")`,
      );
      throw new Error(`${(error as Error).message}; the page shows: ${shown || "nothing"}`);
    }
  }

  const results = (web: string, id: string) => `${web}/results/${id}`;
  const text = (page: Page) => page.evaluate<string>(`document.body.innerText`);
  const has = (snippet: string) => `document.body.innerText.includes(${JSON.stringify(snippet)})`;
  const waitFor = (page: Page, snippet: string, what: string) => page.waitUntil(has(snippet), what);

  /** Clicks the "try again" button of the alert that shows `message`. */
  async function retry(page: Page, message: string) {
    await page.evaluate(`(() => {
      const alert = [...document.querySelectorAll("[role=alert]")].find((el) => el.innerText.includes(${JSON.stringify(message)}));
      [...alert.querySelectorAll("button")].find((b) => b.innerText.includes(${JSON.stringify(COPY.retry)})).click();
    })()`);
  }

  /**
   * No verdict and no certificate block: FastAPI stored no pass (D-03), so the page invents none. After the
   * interview it says the result is still open; before, it says nothing about a result.
   */
  async function assertNoVerdict(page: Page, interviewFinished = true) {
    const body = await text(page);
    assert.equal(body.includes(COPY.verdictOpen), interviewFinished);
    assert.ok(!body.includes(COPY.verdict.passed), "a pass verdict was shown");
    assert.ok(!body.includes(COPY.verdict.not_passed), "a not-passed verdict was shown");
    assert.ok(!body.includes(COPY.issue), "the issue button was shown");
    assert.equal(await page.evaluate<boolean>(`!!document.querySelector("#results-certificate-title")`), false);
  }

  before(async () => {
    owner = await browser((url) => {
      if (url.includes("assessment.requestReport")) calls.report++;
      if (url.includes("assessment.requestFeedback")) calls.feedback++;
    });
    other = await browser((url) => {
      if (url.includes("assessment.requestReport")) otherReportCalls++;
    });
  });

  after(async () => {
    for (const chrome of browsers) await chrome.close();
  });

  // Known application race (useLogin writes the session without cancelling the check in flight): it sends
  // a logged-in person back to /login although both cookies are set. Reproduced deterministically by holding
  // the check's answer until the login has answered. `todo` keeps it visible on every run without failing the
  // suite; it passes once the session write cancels the check first.
  it(
    "keeps a login when the page's earlier session check answers after it",
    { todo: "useLogin must cancel the session check in flight before writing the session" },
    async () => {
      const chrome = await Chrome.launch(f.chrome);
      browsers.push(chrome);
      const page = await chrome.newPage();
      let held: string | null = null;
      let loginAnswered = false;
      chrome.on("Fetch.requestPaused", (params) => {
        const requestId = params.requestId as string;
        if (held === null) held = requestId; // the check sent on mount, before any cookie
        else void page.send("Fetch.continueRequest", { requestId });
      });
      chrome.on("Network.responseReceived", (params) => {
        if ((params.response as { url: string }).url.includes("auth.login")) loginAnswered = true;
      });
      await page.send("Fetch.enable", { patterns: [{ urlPattern: "*auth.getSession*", requestStage: "Response" }] });
      await page.visit(`${f.web}/login`);
      await page.waitUntil(HYDRATED_FORM, "the hydrated login form");
      await until(() => held !== null, "the session check sent on mount");
      await typeInto(page, "#login-email", f.accounts.owner);
      await typeInto(page, "#login-password", f.password);
      await page.evaluate(`document.querySelector("form button[type=submit]").click()`);
      await until(() => loginAnswered, "the login's answer");
      await page.waitUntil(`location.pathname === "/"`, "home after logging in");
      await page.send("Fetch.continueRequest", { requestId: held });
      // The stale "no session" now lands. Logged in, the page must stay home.
      await page.waitUntil(`document.body.innerText.includes("Painel")`, "the home page");
      await sleep(1_000);
      assert.equal(await page.evaluate<string>(`location.pathname`), "/");
    },
  );

  it("logs both accounts in through the real login form", async () => {
    await login(owner, f.accounts.owner);
    await login(other, f.accounts.other);
  });

  it("asks for the report once and shows it pending while the provider is down, with no verdict", async () => {
    await owner.visit(results(f.web, f.ownerAssessment));
    await waitFor(owner, COPY.reportPending, "the report pending");
    assert.equal(calls.report, 1);
    assert.equal(calls.feedback, 0, "the feedback was asked for before the report existed");
    await assertNoVerdict(owner);
  });

  it("stores the report on retry, shows the three scores, then shows the feedback pending", async () => {
    await retry(owner, COPY.reportPending);
    await waitFor(owner, COPY.feedbackPending, "the feedback pending after the report");
    const scores = await owner.evaluate<string[]>(
      `[...document.querySelectorAll("[aria-labelledby=results-scores-title] dd > span:first-child")].map((span) => span.firstChild.textContent)`,
    );
    assert.deepEqual(scores, [SCORE, SCORE, SCORE]);
    assert.equal(calls.report, 2);
    assert.equal(calls.feedback, 1);
  });

  it("stores the feedback on retry and shows its four parts", async () => {
    await retry(owner, COPY.feedbackPending);
    await waitFor(owner, STRENGTH, "the stored feedback");
    const body = await text(owner);
    for (const heading of Object.values(COPY.feedbackParts)) assert.ok(body.includes(heading), heading);
    assert.ok(body.includes(RECOMMENDATION));
    assert.ok(body.includes(COPY.feedbackFooter));
    assert.equal(calls.feedback, 2);
    await assertNoVerdict(owner);
  });

  it("reads both back after a reload without asking for either step again, the status still open", async () => {
    calls.report = 0;
    calls.feedback = 0;
    await owner.visit(results(f.web, f.ownerAssessment));
    await waitFor(owner, STRENGTH, "the stored feedback after a reload");
    assert.deepEqual(calls, { report: 0, feedback: 0 });
    await assertNoVerdict(owner);
  });

  it("issues nothing for an assessment still in progress: FastAPI refuses by eligibility", async () => {
    const answer = await owner.evaluate<{ status: number; body: unknown }>(
      `fetch("/api/trpc/certificate.issueCertificate", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ assessmentId: ${JSON.stringify(f.ownerAssessment)} }) })
        .then(async (r) => ({ status: r.status, body: await r.json() }))`,
    );
    assert.equal(answer.status, 200);
    assert.deepEqual(answer.body, { result: { data: { status: "not_eligible", reason: "not_finished" } } });
  });

  it("fits a 390 px screen without horizontal scrolling", async () => {
    await owner.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    try {
      await owner.visit(results(f.web, f.ownerAssessment));
      await waitFor(owner, STRENGTH, "the stored feedback on a phone");
      const overflow = await owner.evaluate<number>(`document.documentElement.scrollWidth - document.documentElement.clientWidth`);
      assert.ok(overflow <= 0, `the page scrolls sideways by ${overflow}px`);
    } finally {
      await owner.send("Emulation.clearDeviceMetricsOverride");
    }
  });

  it("shows another account's assessment as not found, and an open interview without asking for a report", async () => {
    await other.visit(results(f.web, f.ownerAssessment));
    await waitFor(other, COPY.notFound, "not found for another account");
    const leaked = await text(other);
    assert.ok(!leaked.includes(STRENGTH) && !leaked.includes(COPY.scores), "another account's report leaked");

    await other.visit(results(f.web, f.otherAssessment));
    await waitFor(other, COPY.interviewOpen, "the interview-open notice");
    assert.ok((await text(other)).includes(COPY.backToAssessment));
    assert.equal(otherReportCalls, 0, "a report was asked for before the interview finished");
    await assertNoVerdict(other, false);
  });

  it("shows an id that is not a UUID as not found", async () => {
    await owner.visit(results(f.web, "not-a-uuid"));
    await waitFor(owner, COPY.notFound, "not found for a malformed id");
  });

  it("says the report is unavailable while FastAPI is unreachable, and loads it on retry once it is back", async () => {
    await api("down");
    try {
      await owner.visit(results(f.web, f.ownerAssessment));
      await waitFor(owner, COPY.unavailable, "the unavailable message");
      assert.ok(!(await text(owner)).includes(STRENGTH));
    } finally {
      await api("up");
    }
    await owner.evaluate(
      `[...document.querySelectorAll("main button")].find((b) => b.innerText.includes(${JSON.stringify(COPY.retry)})).click()`,
    );
    await waitFor(owner, STRENGTH, "the stored feedback after the retry");
  });

  it("says the report is unavailable when the deployment has no assessment wiring (503), and sends no session to login", async () => {
    // Same browser, same cookies (they are per host, not per port): logged in, but this FastAPI has no AI.
    await owner.visit(results(f.unwiredWeb, f.ownerAssessment));
    await waitFor(owner, COPY.unavailable, "the unavailable message from an unwired API");
    assert.ok(!(await text(owner)).includes(STRENGTH));

    const anonymous = await browser();
    await anonymous.visit(results(f.web, f.ownerAssessment));
    await anonymous.waitUntil(`location.pathname === "/login"`, "the redirect to /login without a session");
  });
});
