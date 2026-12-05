import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("login opens the protected study shell and system health", async ({ page }) => {
  await page.goto("/system");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "ATLAS" })).toBeVisible();

  await page.getByLabel("Nom d'utilisateur").fill("student");
  await page.getByLabel("Mot de passe").fill(password);
  await page.getByRole("button", { name: "Se connecter" }).click();

  await expect(page).toHaveURL("http://127.0.0.1:8010/system");
  await expect(page.getByRole("heading", { name: "Système", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Tableau de bord" }).click();
  await expect(page.getByRole("heading", { name: "Tableau de bord" })).toBeVisible();

  await page.getByRole("link", { name: "Système", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Système", exact: true })).toBeVisible();

  for (const service of ["api", "database", "worker", "gateway", "router"]) {
    await expect(page.getByTestId(`service-${service}`)).toBeVisible();
  }
  await expect(page.getByTestId("service-api")).toContainText("Fonctionnel");
  await expect(page.getByTestId("service-database")).toContainText("Fonctionnel");
  await expect(page.getByTestId("service-worker")).toContainText("Fonctionnel");
  await expect(page.getByTestId("health-timestamp")).toContainText("Vérifié le");

  await expect(page.getByTestId("doctor-panel")).toBeVisible();
  await expect(page.getByTestId("doctor-panel")).toContainText(
    "Aucun diagnostic exécuté",
  );
  await expect(
    page.getByRole("button", { name: "Lancer le diagnostic" }),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { name: "Système", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Se déconnecter" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/system");
  await expect(page).toHaveURL(/\/login$/);
});
