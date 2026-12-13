import { expect, test } from "@playwright/test";

import {
  emailedCode,
  expectDashboard,
  expectLanding,
  expectNoSidewaysScroll,
  field,
  formReady,
  logIn,
  openForm,
  submitLogin,
} from "./support/actions";
import { stack } from "./support/stack";

test("a forgotten password is replaced with the e-mailed code and ends the other sessions (BR-013)", async ({
  page,
  browser,
}) => {
  const email = stack.accounts.recovering;
  const otherDevice = await (await browser.newContext()).newPage();
  await logIn(otherDevice, email);

  await test.step("ask for the code", async () => {
    await page.goto("/login");
    await page.getByRole("link", { name: "Esqueci minha senha" }).click();
    await expect(page).toHaveURL("/forgotPassword");
    await formReady(page);
    await field(page, "E-mail").fill(email);
    await expectNoSidewaysScroll(page);
    await page.getByRole("button", { name: "Enviar código" }).click();
    await expect(page).toHaveURL("/resetPassword");
  });

  await test.step("set the new password", async () => {
    await field(page, "Código de 6 dígitos").fill(await emailedCode(email, "Redefina sua senha"));
    await field(page, "Nova senha").fill(stack.newPassword);
    await expectNoSidewaysScroll(page);
    await page.getByRole("button", { name: "Salvar nova senha" }).click();
    await expect(page).toHaveURL("/login");
  });

  await test.step("the other device is logged out", async () => {
    await otherDevice.reload();
    await expectLanding(otherDevice);
    await otherDevice.context().close();
  });

  await test.step("the old password is refused, the new one works", async () => {
    await openForm(page, "/login");
    await submitLogin(page, email, stack.password);
    await expect(page.getByText("E-mail ou senha incorretos.")).toBeVisible();
    await submitLogin(page, email, stack.newPassword);
    await expectDashboard(page);
  });
});
