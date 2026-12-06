import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("the interface defaults to English and remembers French after reload", async ({
  page,
}) => {
  await page.goto("/system");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "ATLAS" })).toBeVisible();
  await expect(page.getByLabel("Username")).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page).toHaveTitle("ATLAS — Local study");

  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL("http://127.0.0.1:8010/system");
  await expect(page.getByRole("heading", { name: "System", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  await page.getByRole("link", { name: "System", exact: true }).click();
  await expect(page.getByRole("heading", { name: "System", exact: true })).toBeVisible();

  for (const service of ["api", "database", "worker", "gateway", "router"]) {
    await expect(page.getByTestId(`service-${service}`)).toBeVisible();
  }
  await expect(page.getByTestId("service-api")).toContainText("Operational");
  await expect(page.getByTestId("service-database")).toContainText("Operational");
  await expect(page.getByTestId("service-worker")).toContainText("Operational");
  await expect(page.getByTestId("health-timestamp")).toContainText("Checked");

  await expect(page.getByTestId("doctor-panel")).toBeVisible();
  await expect(page.getByTestId("doctor-panel")).toContainText(
    "No doctor run yet",
  );
  await expect(
    page.getByRole("button", { name: "Run doctor" }),
  ).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await page.getByRole("radio", { name: "French" }).click();
  await expect(
    page.getByRole("heading", { name: "Paramètres" }),
  ).toBeVisible();
  await expect(page.getByTestId("settings-saved")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "fr");
  await expect(page).toHaveTitle("ATLAS — Étude locale");

  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Paramètres" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Tableau de bord" })).toBeVisible();

  await page.getByRole("radio", { name: "Anglais" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/system");
  await expect(page).toHaveURL(/\/login$/);
});
