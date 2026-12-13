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

test("a visitor signs up, confirms the e-mailed code, logs out and logs in again (BR-011, BR-012)", async ({ page }) => {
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

  await test.step("log out", async () => {
    await page.getByRole("button", { name: "Conta" }).click();
    await expect(page.getByText(email)).toBeVisible();
    await page.getByRole("menuitem", { name: "Sair" }).click();
    await expectLanding(page);
    await page.reload();
    await expectLanding(page);
  });

  await test.step("log in: refused with a wrong password, then in, and still in after a reload", async () => {
    await openForm(page, "/login");
    await submitLogin(page, email, `${stack.password}x`);
    await expect(page.getByText("E-mail ou senha incorretos.")).toBeVisible();
    await submitLogin(page, email, stack.password);
    await expectDashboard(page);
    await page.reload();
    await expectDashboard(page);
  });
});
