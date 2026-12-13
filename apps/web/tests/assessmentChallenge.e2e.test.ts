// The challenge screen end to end: headless Chrome → `next start` (the production build) → BFF → FastAPI with
// scripted AI → a disposable PostgreSQL database and Redis. Driven by
// `apps/api/tests/test_assessment_challenge_e2e.py`, which seeds a synthetic account, starts one assessment,
// starts every server and passes the fixture as JSON in `ATTEST_E2E_CHALLENGE`; skipped when that variable is
// unset, as in a plain `pnpm test`. Monaco loads from its CDN, as on the real page.
//
// Each editor's text is set through Monaco's own API, which fires the same change the keyboard does: typed
// keys would pass through Monaco's auto-closing quotes, and the scripted questions cite the exact text.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";

import { Chrome, type Page } from "./support/chrome";

interface Fixture {
  web: string;
  chrome: string;
  password: string;
  email: string;
  assessmentId: string;
  scenario: string;
  statements: string[];
  starters: string[];
  solutions: string[];
  firstQuestion: string;
}

const raw = process.env.ATTEST_E2E_CHALLENGE;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

const HYDRATED_FORM = `Object.keys(document.querySelector("form") ?? {}).some((key) => key.startsWith("__reactProps"))`;
const has = (snippet: string) => `document.body.innerText.includes(${JSON.stringify(snippet)})`;
const label = (part: number) => `Editor SQL da parte ${part}`;

/** The Monaco editor the page gave this accessible label, as an expression. */
const editor = (part: number) =>
  `window.monaco.editor.getEditors().find((e) => e.getRawOptions().ariaLabel === ${JSON.stringify(label(part))})`;

describe("challenge screen, browser to database", { skip: fixture ? false : "ATTEST_E2E_CHALLENGE is not set" }, () => {
  const f = fixture as Fixture;
  let chrome: Chrome;
  let page: Page;
  let submits = 0;
  const challenge = () => `${f.web}/assessment/${f.assessmentId}`;

  async function typeInto(selector: string, text: string) {
    await page.evaluate(
      `(() => { const el = document.querySelector(${JSON.stringify(selector)}); el.focus(); el.select(); document.execCommand("delete"); })()`,
    );
    await page.send("Input.insertText", { text });
  }

  const setCode = (part: number, code: string) => page.evaluate(`${editor(part)}.setValue(${JSON.stringify(code)})`);
  const code = (part: number) => page.evaluate<string>(`${editor(part)}.getValue()`);
  const clickTab = (part: number) =>
    page.evaluate(`[...document.querySelectorAll("[role=tab]")].find((t) => t.innerText.startsWith("Parte ${part}")).click()`);
  const submitButton = `[...document.querySelectorAll("footer button")].find((b) => b.innerText.includes("Enviar solução"))`;
  async function enterExam() {
    await page.waitUntil(
      `[...document.querySelectorAll("button")].some((b) => b.innerText.includes("Entrar na prova"))`,
      "the entry button",
    );
    await page.evaluate(
      `[...document.querySelectorAll("button")].find((b) => b.innerText.includes("Entrar na prova")).click()`,
      { userGesture: true },
    );
    await page.waitUntil(
      `![...document.querySelectorAll("button")].some((b) => b.innerText.includes("Entrar na prova"))`,
      "leaving the entry overlay",
    );
  }

  before(async () => {
    chrome = await Chrome.launch(f.chrome);
    chrome.on("Network.requestWillBeSent", (params) => {
      if ((params.request as { url: string }).url.includes("assessment.submitSolution")) submits++;
    });
    page = await chrome.newPage();
    await page.visit(`${f.web}/login`);
    await page.waitUntil(HYDRATED_FORM, "the hydrated login form");
    await page.waitUntil(
      `performance.getEntriesByType("resource").some((entry) => entry.name.includes("auth.getSession"))`,
      "the login page's own session check",
    );
    await typeInto("#login-email", f.email);
    await typeInto("#login-password", f.password);
    await page.evaluate(`document.querySelector("form button[type=submit]").click()`);
    await page.waitUntil(`location.pathname !== "/login"`, "leaving /login after logging in");
  });

  after(async () => {
    await chrome?.close();
  });

  it("shows the scenario and one tab per part, each part's editor seeded with its starter query", async () => {
    await page.visit(challenge());
    await enterExam();
    await page.waitUntil(has(f.scenario), "the scenario");
    await page.waitUntil(`window.monaco?.editor.getEditors().length === ${f.starters.length}`, "one editor per part");
    const tabs = await page.evaluate<string[]>(`[...document.querySelectorAll("[role=tab]")].map((t) => t.innerText)`);
    assert.deepEqual(
      tabs.filter((tab) => tab.startsWith("Parte")),
      f.starters.map((_, index) => `Parte ${index + 1}`),
    );
    assert.ok(await page.evaluate<boolean>(has(f.statements[0] ?? "")));
    for (const [index, starter] of f.starters.entries()) assert.equal(await code(index + 1), starter);
  });

  it("shows the second part's own statement on its tab", async () => {
    await clickTab(2);
    await page.waitUntil(has(`Enunciado · Parte 2 de ${f.starters.length}`), "the second part's heading");
    assert.ok(await page.evaluate<boolean>(has(f.statements[1] ?? "")));
  });

  it("shows the time left from the stored deadline", async () => {
    await page.waitUntil(`!!document.querySelector("[role=timer]")`, "the timer");
    const shown = await page.evaluate<string>(`document.querySelector("[role=timer]").innerText`);
    assert.match(shown, /^\d{1,2}:\d{2}(:\d{2})?$/);
  });

  it("runs a part on its visible data without submitting, and shows what it returned", async () => {
    await clickTab(1);
    await setCode(1, f.solutions[0] ?? "");
    await page.evaluate(
      `[...document.querySelectorAll("button")].find((b) => b.innerText.includes("Executar") && b.offsetParent !== null).click()`,
    );
    await page.waitUntil(has("Passou nas verificações visíveis."), "the run's result");
    assert.ok(await page.evaluate<boolean>(`/\\d+ linhas?\\./.test(document.body.innerText)`), "the rows it returned");
    assert.equal(submits, 0, "a run submitted the challenge");
  });

  it("marks a blank part on its tab and warns about it in the confirmation, without blocking the send", async () => {
    await setCode(2, "   ");
    // The tab is a flex row: its label and the mark are separate items, joined by whatever whitespace.
    await page.waitUntil(
      `/^Parte 2\\s*·\\s*vazia$/.test([...document.querySelectorAll("[role=tab]")].find((t) => t.innerText.startsWith("Parte 2")).innerText)`,
      "the blank part marked",
    );
    assert.equal(await page.evaluate<boolean>(`${submitButton}.disabled`), false);
    await page.evaluate(`${submitButton}.click()`);
    await page.waitUntil(`!!document.querySelector("[role=alertdialog]")`, "the confirmation");
    await page.waitUntil(has("A parte 2 está sem resposta e conta como não respondida"), "the unanswered part named");
    await page.evaluate(
      `[...document.querySelectorAll("[role=alertdialog] button")].find((b) => b.innerText.includes("Continuar editando")).click()`,
    );
    await page.waitUntil(`!document.querySelector("[role=alertdialog]")`, "the confirmation closed");
    assert.equal(submits, 0);
  });

  it("sends every part's query once, after the confirmation, and opens the interview on its first question", async () => {
    for (const [index, solution] of f.solutions.entries()) await setCode(index + 1, solution);
    await page.waitUntil(`${submitButton}.disabled === false`, "the send button on");
    await page.evaluate(`${submitButton}.click()`);
    await page.waitUntil(`!!document.querySelector("[role=alertdialog]")`, "the confirmation");
    assert.equal(submits, 0, "sent before the confirmation");
    await page.evaluate(
      `[...document.querySelectorAll("[role=alertdialog] button")].find((b) => b.innerText.includes("Enviar solução")).click()`,
    );
    await page.waitUntil(`location.pathname === "/assessment/${f.assessmentId}/interview"`, "the interview page");
    await enterExam();
    await page.waitUntil(has(f.firstQuestion), "the first question");
    assert.equal(submits, 1);
  });

  it("sends a reopened, submitted challenge to its interview", async () => {
    await page.visit(challenge());
    await page.waitUntil(`location.pathname === "/assessment/${f.assessmentId}/interview"`, "the redirect to the interview");
    await enterExam();
    await page.waitUntil(has(f.firstQuestion), "the first question again");
    assert.equal(submits, 1);
  });

  it("answers an assessment that is not the candidate's as not found", async () => {
    await page.visit(`${f.web}/assessment/00000000-0000-4000-8000-000000000000`);
    await page.waitUntil(has("Avaliação não encontrada."), "the not-found message");
  });
});
