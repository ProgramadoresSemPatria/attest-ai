import { readFile } from "node:fs/promises";

import { expect, type Page } from "@playwright/test";

import { stack } from "./stack";

/** Opens a page with a form and waits for React to own it: text typed before that is lost. */
export async function openForm(page: Page, path: string) {
  await page.goto(path);
  await formReady(page);
}

export async function formReady(page: Page) {
  await page.waitForFunction(() => {
    const form = [...document.querySelectorAll("form")].find((candidate) => candidate.checkVisibility());
    return Object.keys(form ?? {}).some((key) => key.startsWith("__reactProps"));
  });
}

/** The field with this label on the page shown: Next keeps the page left behind in the DOM, hidden. */
export function field(page: Page, label: string) {
  return page.getByLabel(label, { exact: true }).filter({ visible: true });
}

export async function submitLogin(page: Page, email: string, password: string) {
  await field(page, "E-mail").fill(email);
  await field(page, "Senha").fill(password);
  await page.getByRole("button", { name: "Entrar", exact: true }).click();
}

/** Logs in through the form and waits for the dashboard. */
export async function logIn(page: Page, email: string, password = stack.password) {
  await openForm(page, "/login");
  await submitLogin(page, email, password);
  await expectDashboard(page);
}

export async function expectDashboard(page: Page) {
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { name: "Histórico" })).toBeVisible();
}

export async function expectLanding(page: Page) {
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { name: "Certificação técnica baseada em evidências." })).toBeVisible();
}

/** The 6-digit code in the last e-mail with this subject sent to this address. */
export async function emailedCode(email: string, subject: string): Promise<string> {
  let code = "";
  await expect(async () => {
    const lines = (await readFile(stack.apiLog, "utf8")).split("\n");
    const sent = lines.findLast((line) => line.includes(`to=${email} subject=${subject}`));
    code = /letter-spacing: 6px;">(\d{6})</.exec(sent ?? "")?.[1] ?? "";
    expect(code, `the code e-mailed to ${email}`).toHaveLength(6);
  }).toPass({ timeout: 10_000 });
  return code;
}

/** Enters the guarded challenge or interview screen with a real click (BR-021). */
export async function enterExam(page: Page) {
  const enter = page.getByRole("button", { name: "Entrar na prova" });
  await expect(enter).toBeVisible();
  await enter.click();
  await expect(enter).toBeHidden();
}

/** From the dashboard to a generated Data Engineer challenge; returns its path. */
export async function startAssessment(page: Page): Promise<string> {
  await page.getByRole("link", { name: "Iniciar avaliação" }).click();
  await page.getByRole("radio", { name: /Data Engineer/ }).check();
  await page.getByRole("button", { name: "Continuar" }).click();
  const generate = page.getByRole("button", { name: "Gerar desafio" });
  await expect(generate).toBeEnabled();
  await generate.click();
  await expect(page).toHaveURL(/\/assessment\/[0-9a-f-]{36}$/);
  await enterExam(page);
  await expect(page.getByText(stack.scenario).first()).toBeVisible();
  return new URL(page.url()).pathname;
}

/** Shows a part's editor: its tab and, on a phone, the part's "Editor" view. */
export async function openEditor(page: Page, part: number) {
  await page.getByRole("tab", { name: new RegExp(`^Parte ${part}`) }).click();
  const editorView = page.getByRole("button", { name: "Editor", exact: true });
  if (await editorView.isVisible()) await editorView.click();
  const editor = page.getByRole("textbox", { name: `Editor SQL da parte ${part}` });
  await expect(editor).toBeAttached({ timeout: 30_000 }); // Monaco comes from its CDN
  return editor;
}

/** Replaces a part's code as a paste would: typed key by key, Monaco would close brackets and quotes itself. */
export async function writeCode(page: Page, part: number, code: string) {
  const editor = await openEditor(page, part);
  await editor.focus();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.insertText(code);
}

/** The page fits the screen: nothing makes it scroll sideways. */
export async function expectNoSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, `sideways scroll on ${page.url()}`).toBeLessThanOrEqual(0);
}
