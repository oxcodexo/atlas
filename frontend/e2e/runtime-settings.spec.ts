import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("ingestion settings save, persist after reload, and reset", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/");

  await page.goto("/settings");
  const panel = page.getByTestId("settings-ingestion");
  await expect(panel).toBeVisible();
  await expect(panel).toContainText("Formula enrichment");

  const threshold = page.getByTestId("ingestion-quality-threshold");
  const formula = page.getByTestId("ingestion-formula-enrichment");
  const fallback = page.getByTestId("ingestion-llamaparse-fallback-enabled");
  const save = page.getByTestId("ingestion-save");
  const reset = page.getByTestId("ingestion-reset");

  await expect(threshold).toHaveValue("0.5");
  await expect(formula).toBeChecked();
  await expect(fallback).toBeChecked();
  await expect(page.getByTestId("ingestion-source-quality_threshold")).toHaveText(
    "Code default",
  );
  await expect(save).toBeDisabled();

  await threshold.fill("0.9");
  await formula.uncheck();
  await fallback.uncheck();
  await expect(page.getByTestId("ingestion-dirty")).toBeVisible();
  await expect(save).toBeEnabled();
  await save.click();

  await expect(page.getByTestId("ingestion-saved")).toBeVisible();
  await expect(page.getByTestId("ingestion-source-quality_threshold")).toHaveText(
    "Database override",
  );

  await page.reload();
  await expect(page.getByTestId("settings-ingestion")).toBeVisible();
  await expect(page.getByTestId("ingestion-quality-threshold")).toHaveValue("0.9");
  await expect(page.getByTestId("ingestion-formula-enrichment")).not.toBeChecked();
  await expect(
    page.getByTestId("ingestion-llamaparse-fallback-enabled"),
  ).not.toBeChecked();
  await expect(page.getByTestId("ingestion-source-quality_threshold")).toHaveText(
    "Database override",
  );

  await page.getByTestId("ingestion-reset").click();
  await expect(page.getByTestId("ingestion-reset-done")).toBeVisible();
  await expect(page.getByTestId("ingestion-quality-threshold")).toHaveValue("0.5");
  await expect(page.getByTestId("ingestion-formula-enrichment")).toBeChecked();
  await expect(
    page.getByTestId("ingestion-llamaparse-fallback-enabled"),
  ).toBeChecked();
  await expect(page.getByTestId("ingestion-source-quality_threshold")).toHaveText(
    "Code default",
  );

  await page.reload();
  await expect(page.getByTestId("ingestion-quality-threshold")).toHaveValue("0.5");
  await expect(page.getByTestId("ingestion-source-quality_threshold")).toHaveText(
    "Code default",
  );
});
