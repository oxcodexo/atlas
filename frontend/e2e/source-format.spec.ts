import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const pdfSource = {
  id: "format-pdf-source",
  document_id: "format-pdf-document",
  course: "ada",
  kind: "td",
  sensitivity: "course",
  title: "Structures de données — TD 1",
  filename: "ada_td.pdf",
  media_type: "application/pdf",
  format: "pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  version: 1,
  status: "ready",
  page_count: 2,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
  trashed_at: null,
  job: null,
};

const docxSource = {
  ...pdfSource,
  id: "format-docx-source",
  document_id: "format-docx-document",
  kind: "notes",
  title: "Notes personnelles",
  filename: "notes.docx",
  media_type:
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  format: "docx",
  sha256: "b".repeat(64),
};

const mdSource = {
  ...pdfSource,
  id: "format-md-source",
  document_id: "format-md-document",
  kind: "notes",
  title: "Notes Markdown",
  filename: "notes.md",
  media_type: "text/markdown",
  format: "md",
  sha256: "d".repeat(64),
};

const trashedSource = {
  ...pdfSource,
  id: "format-trashed-source",
  document_id: "format-trashed-document",
  kind: "exam",
  title: "Examen dans la corbeille",
  filename: "exam.pdf",
  status: "failed",
  version: 2,
  trashed_at: "2026-12-06T10:00:00Z",
  sha256: "c".repeat(64),
};

test("source kind and format are separate badges and their filters compose with Trash", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      const url = new URL(route.request().url());
      const view = url.searchParams.get("view");
      await route.fulfill({
        json: {
          items:
            view === "trash"
              ? [trashedSource]
              : [pdfSource, docxSource, mdSource],
        },
      });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/format-pdf-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...pdfSource, pages: [] } });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources");
  await expect(
    page.locator('label:has([data-testid="sources-kind-filter"])'),
  ).toContainText("Document type");
  const pdfCard = page.getByTestId(`source-${pdfSource.id}`);
  const docxCard = page.getByTestId(`source-${docxSource.id}`);
  const mdCard = page.getByTestId(`source-${mdSource.id}`);
  const trashedCard = page.getByTestId(`source-${trashedSource.id}`);
  await expect(pdfCard).toBeVisible();
  await expect(pdfCard.getByTestId(`source-kind-${pdfSource.id}`)).toHaveText(
    "Tutorial / exercises",
  );
  await expect(pdfCard.getByTestId(`source-format-${pdfSource.id}`)).toHaveText(
    "PDF",
  );
  await expect(pdfCard.getByText(pdfSource.title)).toBeVisible();
  await expect(docxCard.getByTestId(`source-format-${docxSource.id}`)).toHaveText(
    "DOCX",
  );
  await expect(mdCard.getByTestId(`source-format-${mdSource.id}`)).toHaveText(
    "Markdown",
  );

  const kindFilter = page.getByTestId("sources-kind-filter");
  await kindFilter.selectOption("notes");
  await expect(docxCard).toBeVisible();
  await expect(mdCard).toBeVisible();
  await expect(pdfCard).toHaveCount(0);
  await kindFilter.selectOption("all");

  const filter = page.getByTestId("sources-format-filter");
  await filter.selectOption("pdf");
  await expect(pdfCard).toBeVisible();
  await expect(docxCard).toHaveCount(0);
  await expect(mdCard).toHaveCount(0);
  await filter.selectOption("md");
  await expect(mdCard).toBeVisible();
  await expect(pdfCard).toHaveCount(0);
  await expect(docxCard).toHaveCount(0);
  await filter.selectOption("pdf");

  const statusFilter = page.getByTestId("sources-status-filter");
  await expect(trashedCard).toHaveCount(0);

  await page.getByTestId("sources-tab-trash").click();
  await expect(page).toHaveURL(/tab=trash/);
  await expect(trashedCard).toBeVisible();
  await expect(trashedCard).toContainText("Examen dans la corbeille");
  await expect(trashedCard).toContainText("v2");
  await expect(pdfCard).toHaveCount(0);
  await expect(docxCard).toHaveCount(0);

  await kindFilter.selectOption("slides");
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await kindFilter.selectOption("all");

  await filter.selectOption("image");
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await filter.selectOption("pdf");
  await statusFilter.selectOption("failed");
  await expect(trashedCard).toBeVisible();
  await expect(pdfCard).toHaveCount(0);
  await statusFilter.selectOption("ready");
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await statusFilter.selectOption("all");

  await page.getByTestId("sources-tab-active").click();
  await expect(page).not.toHaveURL(/tab=trash/);
  await filter.selectOption("all");
  await expect(pdfCard).toBeVisible();
  await expect(docxCard).toBeVisible();
  await expect(mdCard).toBeVisible();
  await expect(trashedCard).toHaveCount(0);

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("radio", { name: "French" }).click();
  await expect(page.getByRole("heading", { name: "Paramètres" })).toBeVisible();
  await page.getByRole("link", { name: "Sources" }).click();

  await expect(
    page.locator('label:has([data-testid="sources-kind-filter"])'),
  ).toContainText("Type de document");
  await expect(pdfCard.getByTestId(`source-kind-${pdfSource.id}`)).toHaveText(
    "TD / exercices",
  );
  await expect(pdfCard.getByTestId(`source-format-${pdfSource.id}`)).toHaveText(
    "PDF",
  );
  await expect(pdfCard.getByText(pdfSource.title)).toBeVisible();

  const frenchFilter = page.getByTestId("sources-format-filter");
  await expect(frenchFilter.locator("option").first()).toHaveText(
    "Tous les formats",
  );
  await frenchFilter.selectOption("pdf");
  await expect(docxCard).toHaveCount(0);

  await pdfCard.getByRole("link", { name: pdfSource.title }).click();
  await expect(page.getByTestId("viewer-source-kind")).toHaveText("TD / exercices");
  await expect(page.getByTestId("viewer-source-format")).toHaveText("PDF");

  await page.getByRole("link", { name: "Paramètres" }).click();
  await page.locator('input[name="language"][value="en"]').click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
});
