import { expect, test } from "@playwright/test";

import {
  enterExam,
  expectDashboard,
  expectNoSidewaysScroll,
  logIn,
  openEditor,
  startAssessment,
  writeCode,
} from "./support/actions";
import { stack } from "./support/stack";

test("an assessment is resumed from the dashboard with its draft, then abandoned (BR-014, BR-020)", async ({ page }) => {
  await logIn(page, stack.accounts.returning);
  const challenge = await startAssessment(page);
  const draft = "SELECT 42 AS kept_draft";

  await test.step("leave the challenge half done and resume it", async () => {
    await writeCode(page, 1, draft);
    await expect(page.getByText("kept_draft").filter({ visible: true })).toBeVisible();
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Data Engineer" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Iniciar avaliação" })).toBeDisabled();
    await expectNoSidewaysScroll(page);
    await page.getByRole("link", { name: "Retomar" }).click();
    await expect(page).toHaveURL(challenge);
    await enterExam(page);
    await openEditor(page, 1);
    await expect(page.getByText("kept_draft").filter({ visible: true })).toBeVisible();
  });

  await test.step("abandon it, after the confirmation", async () => {
    const dialog = page.getByRole("alertdialog");
    await page.goto("/");
    await page.getByRole("button", { name: "Abandonar", exact: true }).click();
    await dialog.getByRole("button", { name: "Continuar avaliação" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole("link", { name: "Retomar" })).toBeVisible();

    await page.getByRole("button", { name: "Abandonar", exact: true }).click();
    await dialog.getByRole("button", { name: "Abandonar avaliação" }).click();
    await expect(page.getByText("Abandonada").filter({ visible: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Retomar" })).toBeHidden();
    await expect(page.getByText(/Data Engineer reabre em \d{2}\/\d{2}\/\d{4}/)).toBeVisible();
  });

  await test.step("the track waits: it cannot be picked again now", async () => {
    await page.reload();
    await expectDashboard(page);
    await page.getByRole("link", { name: "Iniciar avaliação" }).click();
    await expect(page.getByRole("radio", { name: /Data Engineer/ })).toBeDisabled();
    await expect(page.getByText(/^Reabre em/)).toBeVisible();
    await expectNoSidewaysScroll(page);
  });
});
