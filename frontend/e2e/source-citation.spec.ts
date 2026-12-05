import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const sourceId = "1b4e28ba-2fa1-11d2-883f-0016d3cca427";

const source = {
  id: sourceId,
  document_id: "3c6e28ba-2fa1-11d2-883f-0016d3cca427",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données",
  filename: "ada.pdf",
  media_type: "application/pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  version: 1,
  status: "ready",
  page_count: 2,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
  archived_at: null,
  job: null,
  pages: [
    {
      id: "page-1",
      page_number: 1,
      engine: "docling",
      markdown: "# Liste chainee\n\nUne liste chainee stocke des noeuds.",
      text: "Liste chainee\nUne liste chainee stocke des noeuds.",
      quality_score: 0.94,
      quality_status: "pass",
      language: "fr",
      width: 595,
      height: 842,
      blocks: [
        {
          kind: "text",
          text: "Une liste chainee stocke des noeuds.",
          markdown: "Une liste chainee stocke des noeuds.",
          bbox: [0.1, 0.1, 0.8, 0.2],
        },
      ],
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    },
    {
      id: "page-2",
      page_number: 2,
      engine: "docling",
      markdown: "# Complexité\n\nLa contrainte principale est le temps.",
      text: "Complexité\nLa contrainte principale est le temps.",
      quality_score: 0.92,
      quality_status: "pass",
      language: "fr",
      width: 595,
      height: 842,
      blocks: [
        {
          kind: "text",
          text: "La contrainte principale est le temps.",
          markdown: "La contrainte principale est le temps.",
          bbox: [0.2, 0.4, 0.8, 0.5],
        },
      ],
      created_at: "2026-12-05T10:00:00Z",
      updated_at: "2026-12-05T10:00:00Z",
    },
  ],
};

test("a citation link opens its page and draws the cited box", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Nom d'utilisateur").fill("student");
  await page.getByLabel("Mot de passe").fill(password);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("heading", { name: "Tableau de bord" })).toBeVisible();

  await page.route(new RegExp(`/api/sources/${sourceId}(\\?.*)?$`), async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: source });
      return;
    }
    await route.continue();
  });

  await page.goto(`/sources/${sourceId}?page=2&bbox=0.1,0.2,0.6,0.3`);

  await expect(page.getByRole("heading", { name: "Page 2" })).toBeVisible();
  const highlight = page.getByTestId("bbox-highlight");
  await expect(highlight).toBeVisible();
  await expect(highlight).toHaveAttribute("style", /left: 10%/);
  await expect(highlight).toHaveAttribute("style", /top: 20%/);
  await expect(highlight).toHaveAttribute("style", /width: 50%/);
  await expect(highlight).toHaveAttribute("style", /height: 10%/);
  await expect(
    page.getByRole("button", { name: /Page 2/ }),
  ).toHaveClass(/active/);

  await page.goto(`/sources/${sourceId}?page=2&quote=contrainte`);
  await expect(page.getByTestId("bbox-highlight")).toBeVisible();
  await expect(page.getByTestId("bbox-highlight")).toHaveAttribute(
    "style",
    /left: 20%/,
  );

  await page.getByRole("button", { name: /Page 1/ }).click();
  await expect(page.getByRole("heading", { name: "Page 1" })).toBeVisible();
  await expect(page.getByTestId("bbox-highlight")).toHaveCount(0);
});
