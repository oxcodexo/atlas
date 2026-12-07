import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const pdfSource = {
  id: "search-pdf-source",
  document_id: "search-pdf-document",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données",
  filename: "ada.pdf",
  media_type: "application/pdf",
  format: "pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  version: 1,
  status: "ready",
  page_count: 2,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
  archived_at: null,
  job: null,
};

const docxSource = {
  ...pdfSource,
  id: "search-docx-source",
  document_id: "search-docx-document",
  course: "euler",
  kind: "td",
  title: "Notes de TD",
  filename: "notes.docx",
  media_type:
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  format: "docx",
  sha256: "b".repeat(64),
};

const pdfPage = {
  id: "search-pdf-page-2",
  page_number: 2,
  engine: "docling",
  markdown: "# Complexité\n\nLa contrainte principale est le temps.",
  text: "Complexité\nLa contrainte principale est le temps.",
  quality_score: 0.94,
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
};

const resultFor = (
  source: typeof pdfSource,
  page: number,
  bbox: number[],
  snippet: string,
) => ({
  result_type: "source" as const,
  result_id: `chunk:${source.id}-chunk`,
  chunk_id: `${source.id}-chunk`,
  chunk_index: 0,
  text: snippet.replace(/<\/?mark>/g, ""),
  snippet,
  score: 0.5,
  rrf_score: 0.5,
  boost: 0,
  matched_by: ["fulltext"] as const,
  page,
  bbox,
  citation_anchor: `/sources/${source.id}?page=${page}&bbox=${bbox.join(",")}`,
  citation_url: `http://127.0.0.1:8010/sources/${source.id}?page=${page}&bbox=${bbox.join(",")}`,
  source_id: source.id,
  course: source.course,
  kind: source.kind,
  format: source.format,
  status: source.status,
  source,
  evidence: [
    {
      source_id: source.id,
      page,
      quote: snippet.replace(/<\/?mark>/g, ""),
      bbox,
      resolved: true,
      issues: [],
      citation_anchor: `/sources/${source.id}?page=${page}&bbox=${bbox.join(",")}`,
      citation_url: `http://127.0.0.1:8010/sources/${source.id}?page=${page}&bbox=${bbox.join(",")}`,
      source,
      source_page_id: null,
    },
  ],
});

const pdfResult = resultFor(
  pdfSource,
  2,
  [0.2, 0.4, 0.8, 0.5],
  "La <mark>contrainte</mark> principale est le temps.",
);
const docxResult = resultFor(
  docxSource,
  1,
  [0.1, 0.1, 0.7, 0.2],
  "La <mark>boucle</mark> parcourt une liste de valeurs.",
);

test("search filters by course, kind, and format and opens the cited passage", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/");

  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }

  await page.route(/\/api\/search(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const course = url.searchParams.get("course");
    const kind = url.searchParams.get("kind");
    const format = url.searchParams.get("format");
    const items = [pdfResult, docxResult].filter(
      (item) =>
        (!course || item.course === course) &&
        (!kind || item.kind === kind) &&
        (!format || item.format === format),
    );
    await route.fulfill({
      json: {
        query: url.searchParams.get("q"),
        degraded: false,
        degraded_reason: null,
        degraded_error: null,
        embedding_model: "openai/text-embedding-3-small",
        items,
      },
    });
  });
  await page.route(new RegExp(`/api/sources/${pdfSource.id}(\\?.*)?$`), async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: { ...pdfSource, pages: [pdfPage] },
      });
      return;
    }
    await route.continue();
  });

  await page.goto("/search?q=contrainte");
  const pdfResultCard = page.getByTestId(`search-result-${pdfResult.chunk_id}`);
  const docxResultCard = page.getByTestId(`search-result-${docxResult.chunk_id}`);
  await expect(pdfResultCard).toBeVisible();
  await expect(docxResultCard).toBeVisible();
  await expect(pdfResultCard.getByTestId(`search-snippet-${pdfResult.chunk_id}`)).toContainText(
    "contrainte",
  );
  await expect(
    pdfResultCard.getByTestId(`search-result-format-${pdfResult.chunk_id}`),
  ).toHaveText("PDF");
  await expect(
    docxResultCard.getByTestId(`search-result-format-${docxResult.chunk_id}`),
  ).toHaveText("DOCX");
  await expect(pdfResultCard.getByTestId(`search-result-link-${pdfResult.chunk_id}`)).toHaveAttribute(
    "href",
    pdfResult.citation_anchor,
  );

  await page.getByTestId("search-kind").selectOption("td");
  await expect(docxResultCard).toBeVisible();
  await expect(pdfResultCard).toHaveCount(0);

  await page.getByTestId("search-course").selectOption("ada");
  await expect(page.getByTestId("search-empty")).toBeVisible();

  await page.getByTestId("search-kind").selectOption("all");
  await expect(pdfResultCard).toBeVisible();
  await expect(docxResultCard).toHaveCount(0);

  await page.getByTestId("search-format").selectOption("docx");
  await expect(page.getByTestId("search-empty")).toBeVisible();
  await page.getByTestId("search-format").selectOption("all");
  await page.getByTestId("search-course").selectOption("all");
  await expect(pdfResultCard).toBeVisible();
  await expect(docxResultCard).toBeVisible();

  await page.getByTestId(`search-open-${pdfResult.chunk_id}`).click();
  await expect(page).toHaveURL(/\/sources\/search-pdf-source\?page=2&bbox=/);
  await expect(page.getByRole("heading", { name: "Page 2" })).toBeVisible();
  await expect(page.getByTestId("bbox-highlight")).toHaveAttribute(
    "style",
    /left: 20%/,
  );

  await page.goto("/settings");
  await page.getByRole("radio", { name: "French" }).click();
  await expect(page.getByRole("heading", { name: "Paramètres" })).toBeVisible();
  await page.getByRole("link", { name: "Recherche" }).click();
  await expect(page.getByRole("heading", { name: "Recherche" })).toBeVisible();
  await expect(page.getByTestId("search-query")).toBeVisible();
  await page.getByTestId("search-query").fill("contrainte");
  await page.getByTestId("search-submit").click();
  await expect(pdfResultCard).toBeVisible();
});
