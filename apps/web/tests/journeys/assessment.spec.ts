import { expect, test } from "@playwright/test";

import { enterExam, expectNoSidewaysScroll, logIn, openEditor, startAssessment, writeCode } from "./support/actions";
import { stack } from "./support/stack";

test("an assessment goes from its start to a certificate anyone can check (BR-004, BR-006 to BR-009)", async ({
  page,
  browser,
}) => {
  await logIn(page, stack.accounts.candidate);
  const challenge = await startAssessment(page);
  await expectNoSidewaysScroll(page);

  await test.step("solve both parts and run one on its visible data", async () => {
    for (const [index, solution] of stack.solutions.entries()) await writeCode(page, index + 1, solution);
    await openEditor(page, 1);
    await page.getByRole("button", { name: "Executar" }).click();
    await expect(page.getByText("Passou nas verificações visíveis.")).toBeVisible();
    await expectNoSidewaysScroll(page);
  });

  await test.step("send once, after the confirmation", async () => {
    await page.getByRole("button", { name: "Enviar solução" }).click();
    const dialog = page.getByRole("alertdialog");
    await expect(dialog).toContainText("Depois do envio você não pode alterá-la");
    await dialog.getByRole("button", { name: "Enviar solução" }).click();
    await expect(page).toHaveURL(`${challenge}/interview`);
  });

  await test.step("answer the interview", async () => {
    await enterExam(page);
    for (const [index, question] of stack.questions.entries()) {
      await expect(page.getByRole("heading", { name: question })).toBeVisible();
      await expect(page.getByText(`Pergunta ${index + 1} de ${stack.questions.length}`)).toBeVisible();
      await page.getByLabel("Sua resposta").fill(stack.answers[index] ?? "");
      await expectNoSidewaysScroll(page);
      await page.getByRole("button", { name: "Responder" }).click();
    }
    await expect(page).toHaveURL(challenge.replace("/assessment/", "/results/"));
  });

  await test.step("read the grade and the feedback", async () => {
    await expect(page.getByText("Aprovado", { exact: true })).toBeVisible();
    await expect(page.getByRole("progressbar", { name: "Competência técnica" })).toHaveAttribute("aria-valuenow", "100");
    await expect(page.getByRole("heading", { name: "O que você fez bem" })).toBeVisible();
    await expectNoSidewaysScroll(page);
  });

  const link = await test.step("ask for the certificate, giving the name it needs", async () => {
    await page.getByRole("button", { name: "Emitir certificado" }).click();
    await page.getByLabel("Nome completo").fill(stack.candidateName);
    await page.getByRole("button", { name: "Salvar nome" }).click();
    await expect(page.getByRole("heading", { name: "Certificado emitido" })).toBeVisible();
    await expectNoSidewaysScroll(page);
    const href = await page.getByRole("link", { name: /\/verify\/[0-9a-f]{64}$/ }).first().getAttribute("href");
    expect(href).toMatch(/\/verify\/[0-9a-f]{64}$/);
    return href ?? "";
  });

  await test.step("a recruiter without an account opens the public page", async () => {
    const recruiter = await (await browser.newContext()).newPage();
    await recruiter.goto(link);
    await expect(recruiter.getByRole("heading", { name: "Certificado válido" })).toBeVisible();
    await expect(recruiter.getByText(stack.candidateName)).toBeVisible();
    await expect(recruiter.getByText("Data Engineer")).toBeVisible();
    // Only the summary: nothing of the account, scores, code or interview (BR-009).
    const shown = await recruiter.locator("body").innerText();
    for (const hidden of [
      stack.accounts.candidate,
      "shop_orders",
      "Competência técnica",
      "Raciocínio",
      "Independence Score",
      ...stack.answers,
    ]) {
      expect(shown).not.toContain(hidden);
    }
    await expectNoSidewaysScroll(recruiter);
    await recruiter.context().close();
  });

  await test.step("the dashboard lists the pass and its certificate", async () => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: `Olá, ${stack.candidateName.split(" ")[0]}` })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Certificados" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Página de verificação do certificado Data Engineer" })).toBeVisible();
    await expect(page.getByText("Aprovado").filter({ visible: true })).toBeVisible();
    await expectNoSidewaysScroll(page);
  });
});
