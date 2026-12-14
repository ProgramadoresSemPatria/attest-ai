import { expect, test } from "@playwright/test";

import {
  emailedCode,
  expectDashboard,
  expectLanding,
  expectNoSidewaysScroll,
  field,
  formReady,
  openForm,
  submitLogin,
} from "./support/actions";
import { stack } from "./support/stack";

test("a visitor signs up, confirms the e-mailed code, changes the password, logs out and logs in again (BR-011, BR-012, BR-022)", async ({ page }) => {
  const email = stack.accounts.newcomer;

  await test.step("sign up from the landing page", async () => {
    await page.goto("/");
    await expectLanding(page);
    await expectNoSidewaysScroll(page);
    await page.getByRole("main").getByRole("link", { name: "Criar conta" }).click();
    await expect(page).toHaveURL("/signup");
    await formReady(page);
    await field(page, "E-mail").fill(email);
    await field(page, "Senha").fill(stack.password);
    await expectNoSidewaysScroll(page);
    await page.getByRole("button", { name: "Criar conta" }).click();
    await expect(page).toHaveURL("/verifyEmail");
  });

  await test.step("refuse a wrong code, accept the e-mailed one", async () => {
    const code = await emailedCode(email, "Confirme seu e-mail");
    const wrong = code === "000000" ? "111111" : "000000";
    await field(page, "Código de 6 dígitos").fill(wrong);
    await page.getByRole("button", { name: "Confirmar e-mail" }).click();
    await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL("/verifyEmail");

    // Emptied first: over a full code, the field takes only the first digit of a pasted one.
    await field(page, "Código de 6 dígitos").fill("");
    await field(page, "Código de 6 dígitos").fill(code);
    await page.getByRole("button", { name: "Confirmar e-mail" }).click();
    await expectDashboard(page);
    await expect(page.getByText("Você ainda não fez nenhuma avaliação.")).toBeVisible();
  });

  const newPassword = `${stack.password}New1`;
  await test.step("change the password and stay logged in", async () => {
    await page.getByRole("button", { name: "Conta" }).click();
    await page.getByRole("menuitem", { name: "Trocar senha" }).click();
    await expect(page).toHaveURL("/changePassword");
    await formReady(page);
    await expectNoSidewaysScroll(page);
    await field(page, "Senha atual").fill(`${stack.password}x`);
    await field(page, "Nova senha").fill(newPassword);
    await page.getByRole("button", { name: "Salvar nova senha" }).click();
    await expect(page.getByText("A senha atual está incorreta.")).toBeVisible();
    await field(page, "Senha atual").fill(stack.password);
    await page.getByRole("button", { name: "Salvar nova senha" }).click();
    await expectDashboard(page);
    await page.reload();
    await expectDashboard(page);
  });

  await test.step("log out", async () => {
    await page.getByRole("button", { name: "Conta" }).click();
    await expect(page.getByText(email)).toBeVisible();
    await page.getByRole("menuitem", { name: "Sair" }).click();
    await expectLanding(page);
    await page.reload();
    await expectLanding(page);
  });

  await test.step("log in: refused with the old password, then in, and still in after a reload", async () => {
    await openForm(page, "/login");
    await submitLogin(page, email, stack.password);
    await expect(page.getByText("E-mail ou senha incorretos.")).toBeVisible();
    await submitLogin(page, email, newPassword);
    await expectDashboard(page);
    await page.reload();
    await expectDashboard(page);
  });
});
