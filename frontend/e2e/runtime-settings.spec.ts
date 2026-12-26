import { expect, test, type Locator } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

async function expectChecked(locator: Locator, checked: boolean): Promise<void> {
  await expect(locator).toHaveAttribute(
    "aria-checked",
    checked ? "true" : "false",
  );
}

async function setChecked(locator: Locator, checked: boolean): Promise<void> {
  if ((await locator.getAttribute("aria-checked")) !== String(checked)) {
    await locator.click();
  }
}

test("ingestion settings save, persist after reload, and reset", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

  await page.goto("/settings");
  const panel = page.getByTestId("settings-ingestion");
  await expect(panel).toBeVisible();
  await expect(panel).toContainText("Formula enrichment");

  const threshold = page.getByTestId("ingestion-quality-threshold");
  const formula = page.getByTestId("ingestion-formula-enrichment");
  const fallback = page.getByTestId("ingestion-llamaparse-fallback-enabled");
  const source = page.getByTestId("ingestion-source-quality_threshold");
  const save = page.getByTestId("ingestion-save");
  const reset = page.getByTestId("ingestion-reset");

  // The e2e stack may inherit the three environment defaults, so capture the
  // starting state instead of assuming code defaults.
  await expect(threshold).not.toHaveValue("");
  const initialThreshold = await threshold.inputValue();
  const initialFormula =
    (await formula.getAttribute("aria-checked")) === "true";
  const initialFallback =
    (await fallback.getAttribute("aria-checked")) === "true";
  const initialSource = (await source.textContent())?.trim() ?? "";
  expect(initialSource).not.toBe("");

  const targetThreshold = initialThreshold === "0.9" ? "0.4" : "0.9";
  const targetFormula = !initialFormula;
  const targetFallback = !initialFallback;

  await expect(save).toBeDisabled();

  await threshold.fill(targetThreshold);
  await setChecked(formula, targetFormula);
  await setChecked(fallback, targetFallback);
  await expectChecked(formula, targetFormula);
  await expectChecked(fallback, targetFallback);
  await expect(page.getByTestId("ingestion-dirty")).toBeVisible();
  await expect(save).toBeEnabled();
  await save.click();

  await expect(page.getByTestId("ingestion-saved")).toBeVisible();
  await expect(source).toHaveText("Database override");

  await page.reload();
  await expect(panel).toBeVisible();
  await expect(threshold).toHaveValue(targetThreshold);
  await expectChecked(formula, targetFormula);
  await expectChecked(fallback, targetFallback);
  await expect(source).toHaveText("Database override");

  await reset.click();
  await expect(page.getByTestId("ingestion-reset-done")).toBeVisible();
  await expect(threshold).toHaveValue(initialThreshold);
  await expectChecked(formula, initialFormula);
  await expectChecked(fallback, initialFallback);
  await expect(source).toHaveText(initialSource);

  await page.reload();
  await expect(threshold).toHaveValue(initialThreshold);
  await expectChecked(formula, initialFormula);
  await expectChecked(fallback, initialFallback);
  await expect(source).toHaveText(initialSource);

  await threshold.fill("2");
  await expect(save).toBeEnabled();
  await save.click();
  const thresholdError = page.getByTestId(
    "ingestion-field-error-quality_threshold",
  );
  await expect(thresholdError).toBeVisible();
  await expect(threshold).toHaveAttribute("aria-invalid", "true");
  await expect(threshold).toHaveAttribute(
    "aria-describedby",
    /ingestion-field-error-quality_threshold/,
  );
  await expect(threshold).toBeFocused();
});
