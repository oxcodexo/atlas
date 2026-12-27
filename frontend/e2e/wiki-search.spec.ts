import { expect, test, type Page } from "@playwright/test";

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
  trashed_at: null,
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

function resultFor(
  source: typeof pdfSource,
  page: number,
  bbox: number[],
  snippet: string,
) {
  const anchor = `/sources/${source.id}?page=${page}&bbox=${bbox.join(",")}`;
  return {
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
    citation_anchor: anchor,
    citation_url: `http://127.0.0.1:8010${anchor}`,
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
        citation_anchor: anchor,
        citation_url: `http://127.0.0.1:8010${anchor}`,
        source,
        source_page_id: null,
      },
    ],
  };
}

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

const evidenceAnchor = "/sources/search-pdf-source?page=2&bbox=0.2,0.4,0.8,0.5";

const wikiResult = {
  result_type: "wiki" as const,
  result_id: "wiki:ada.note.recursion",
  id: "ada.note.recursion",
  course: "ada" as const,
  type: "note" as const,
  title: "Récursivité notes",
  origin: "student" as const,
  ai_generated: false,
  status: "approved" as const,
  path: "ada/notes/recursion.md",
  snippet: "Une fonction <mark>récursive</mark> s'appelle elle-même.",
  citation_anchor: "/wiki/ada.note.recursion",
  citation_url: "http://127.0.0.1:8010/wiki/ada.note.recursion",
  evidence: [
    {
      source_id: pdfSource.id,
      page: 2,
      quote: "La contrainte principale est le temps.",
      bbox: [0.2, 0.4, 0.8, 0.5],
      resolved: true,
      issues: [],
      citation_anchor: evidenceAnchor,
      citation_url: `http://127.0.0.1:8010${evidenceAnchor}`,
      source: {
        id: pdfSource.id,
        course: pdfSource.course,
        kind: pdfSource.kind,
        title: pdfSource.title,
        filename: pdfSource.filename,
        version: pdfSource.version,
        status: pdfSource.status,
      },
      source_page_id: null,
    },
  ],
  score: 0.8,
  rrf_score: 0.7,
  boost: 0.1,
  matched_by: ["fulltext"] as const,
};

const conceptPage = {
  id: "ada.concept.recursion",
  course: "ada" as const,
  type: "concept" as const,
  title: "Recursion concept",
  origin: "student" as const,
  ai_generated: false,
  status: "approved" as const,
  path: "ada/concepts/recursion.md",
  snippet: "A recursive function calls itself.",
  score: 1,
};

const draftPage = {
  ...conceptPage,
  id: "euler.note.draft",
  course: "euler" as const,
  type: "note" as const,
  title: "Draft note",
  status: "draft" as const,
  path: "euler/notes/draft.md",
};

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
}

async function useEnglish(page: Page) {
  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }
}

async function useFrench(page: Page) {
  await page.goto("/settings");
  const french = page.locator('input[name="language"][value="fr"]');
  if (!(await french.isChecked())) {
    await french.click();
    await expect(
      page.getByRole("heading", { name: "Paramètres" }),
    ).toBeVisible();
  }
}

test("Wiki merges wiki and source search with URL state and citations", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  await page.route(/\/api\/search(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const q = url.searchParams.get("q") ?? "";
    if (q === "boom") {
      await route.fulfill({
        status: 500,
        json: {
          error: { code: "http.error", message: "The search failed." },
        },
      });
      return;
    }
    const course = url.searchParams.get("course");
    const kind = url.searchParams.get("kind");
    const format = url.searchParams.get("format");
    const sources = [pdfResult, docxResult].filter(
      (item) =>
        (!course || item.course === course) &&
        (!kind || item.kind === kind) &&
        (!format || item.format === format),
    );
    const wikis = [wikiResult].filter(
      (item) => !course || item.course === course,
    );
    const items = q === "introuvable" ? [] : [...sources, ...wikis];
    const degraded = q === "récursivité";
    await route.fulfill({
      json: {
        query: q,
        degraded,
        degraded_reason: degraded ? "embedding.router_unreachable" : null,
        degraded_error: degraded
          ? {
              code: "embedding.router_unreachable",
              message: "The embedding provider is unreachable.",
              details: {},
            }
          : null,
        embedding_model: "openai/text-embedding-3-small",
        items,
      },
    });
  });
  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({ json: { query: "", items: [] } });
  });
  await page.route(
    new RegExp(`/api/sources/${pdfSource.id}(\\?.*)?$`),
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: { ...pdfSource, pages: [pdfPage] } });
        return;
      }
      await route.continue();
    },
  );

  await expect(
    page.getByRole("navigation").getByRole("link", { name: "Search" }),
  ).toHaveCount(0);

  await page.goto("/search?q=récursivité&course=ada&kind=slides&format=pdf");
  await expect(page).toHaveURL(/\/wiki\?/);
  const redirected = new URL(page.url());
  expect(redirected.pathname).toBe("/wiki");
  expect(redirected.searchParams.get("q")).toBe("récursivité");
  expect(redirected.searchParams.get("course")).toBe("ada");
  expect(redirected.searchParams.get("kind")).toBe("slides");
  expect(redirected.searchParams.get("format")).toBe("pdf");

  const wikiGroup = page.getByTestId("wiki-search-wiki-group");
  const sourceGroup = page.getByTestId("wiki-search-source-group");
  await expect(wikiGroup).toBeVisible();
  await expect(sourceGroup).toBeVisible();
  await expect(
    wikiGroup.getByRole("heading", { name: /Wiki pages/ }),
  ).toBeVisible();
  await expect(
    sourceGroup.getByRole("heading", { name: /Source passages/ }),
  ).toBeVisible();
  await expect(page.getByTestId("wiki-search-degraded")).toContainText(
    "full-text matches only",
  );
  await expect(page.getByTestId("wiki-search-type")).toHaveCount(0);
  await expect(page.getByTestId("wiki-search-status")).toHaveCount(0);

  const sourceCard = page.getByTestId(
    `wiki-search-source-${pdfResult.chunk_id}`,
  );
  await expect(sourceCard).toBeVisible();
  await expect(
    sourceCard.getByTestId(`wiki-search-source-link-${pdfResult.chunk_id}`),
  ).toHaveAttribute("href", pdfResult.citation_anchor);
  await expect(
    sourceCard.getByTestId(`wiki-search-source-kind-${pdfResult.chunk_id}`),
  ).toHaveText("Slides");
  await expect(
    sourceCard.getByTestId(`wiki-search-source-format-${pdfResult.chunk_id}`),
  ).toHaveText("PDF");
  await expect(
    sourceCard.getByTestId(
      `wiki-search-source-sensitivity-${pdfResult.chunk_id}`,
    ),
  ).toHaveText("Course");
  await expect(
    sourceCard.getByTestId(`wiki-search-source-page-${pdfResult.chunk_id}`),
  ).toHaveText("Page 2");
  await expect(sourceCard).toContainText(
    "ADA — Python Programming & Data Structures",
  );
  await expect(sourceCard).toContainText("ada.pdf");
  await expect(sourceCard).toContainText("v1");
  await expect(
    sourceCard.getByTestId(`wiki-search-source-snippet-${pdfResult.chunk_id}`).locator(
      "mark",
    ),
  ).toHaveText("contrainte");

  const wikiCard = page.getByTestId(`wiki-search-wiki-${wikiResult.id}`);
  await expect(wikiCard).toBeVisible();
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-link-${wikiResult.id}`),
  ).toHaveAttribute("href", wikiResult.citation_anchor);
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-status-${wikiResult.id}`),
  ).toHaveText("Approved");
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-type-${wikiResult.id}`),
  ).toHaveText("Note");
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-origin-${wikiResult.id}`),
  ).toHaveText("Notes");
  await expect(wikiCard).toContainText("ADA — Python Programming & Data Structures");
  await expect(wikiCard).toContainText(wikiResult.path);
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-snippet-${wikiResult.id}`).locator("mark"),
  ).toHaveText("récursive");
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-evidence-${wikiResult.id}`),
  ).toContainText("1 cited passage");
  await expect(
    wikiCard.getByTestId(`wiki-search-wiki-evidence-link-${wikiResult.id}`),
  ).toHaveAttribute("href", evidenceAnchor);

  await page.getByTestId(`wiki-search-source-open-${pdfResult.chunk_id}`).click();
  await expect(page).toHaveURL(/\/sources\/search-pdf-source\?page=2&bbox=/);
  await expect(page.getByRole("heading", { name: "Page 2" })).toBeVisible();
  await expect(page.getByTestId("bbox-highlight")).toHaveAttribute(
    "style",
    /left: 20%/,
  );

  await page.goto("/wiki?q=récursivité&course=ada&kind=slides&format=pdf");
  await expect(sourceCard).toBeVisible();
  await expect(wikiCard).toBeVisible();

  await page.getByTestId("wiki-search-format").selectOption("all");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("format"))
    .toBeNull();
  await page.getByTestId("wiki-search-kind").selectOption("td");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("kind"))
    .toBe("td");
  await expect(sourceCard).toHaveCount(0);
  await expect(wikiCard).toBeVisible();

  await page.getByTestId("wiki-search-course").selectOption("euler");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBe("euler");
  const docxCard = page.getByTestId(`wiki-search-source-${docxResult.chunk_id}`);
  await expect(docxCard).toBeVisible();
  await expect(wikiCard).toHaveCount(0);
  await expect(page.getByTestId("wiki-search-wiki-empty")).toBeVisible();

  await page.reload();
  await expect(page.getByTestId("wiki-search")).toHaveValue("récursivité");
  await expect(page.getByTestId("wiki-search-course")).toHaveValue("euler");
  await expect(page.getByTestId("wiki-search-kind")).toHaveValue("td");
  await expect(docxCard).toBeVisible();

  await page.getByTestId("wiki-search").fill("introuvable");
  await page.getByTestId("wiki-search-submit").click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("q"))
    .toBe("introuvable");
  await expect(page.getByTestId("wiki-search-empty")).toBeVisible();

  await page.getByTestId("wiki-search").fill("boom");
  await page.getByTestId("wiki-search-submit").click();
  await expect(page.getByTestId("wiki-search-error")).toBeVisible();

  await page.getByTestId("wiki-search").fill("");
  await page.getByTestId("wiki-search-submit").click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("q"))
    .toBeNull();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBe("euler");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("kind"))
    .toBeNull();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("format"))
    .toBeNull();
  await expect(page.getByTestId("wiki-search-course")).toHaveValue("euler");
  await expect(page.getByTestId("wiki-search-type")).toBeVisible();

  await page.getByTestId("wiki-search-type").selectOption("concept");
  await page.getByTestId("wiki-search-status").selectOption("draft");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("status"))
    .toBe("draft");
  await page.getByTestId("wiki-search").fill("récursivité");
  await page.getByTestId("wiki-search-submit").click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("q"))
    .toBe("récursivité");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("type"))
    .toBeNull();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("status"))
    .toBeNull();
  await expect(docxCard).toBeVisible();
});

test("Wiki browse keeps course, collection, and status filters in the URL", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    const course = url.searchParams.get("course");
    const type = url.searchParams.get("type");
    const status = url.searchParams.get("status");
    const items = [conceptPage, draftPage].filter(
      (item) =>
        (!course || item.course === course) &&
        (!type || item.type === type) &&
        (!status || item.status === status),
    );
    await route.fulfill({ json: { query: "", items } });
  });

  await page.goto("/wiki");
  await expect(page.getByTestId("wiki-search-browse")).toBeVisible();
  await expect(page.getByTestId("wiki-search-kind")).toHaveCount(0);
  await expect(page.getByTestId("wiki-search-format")).toHaveCount(0);

  const conceptResult = page.getByTestId(`wiki-result-${conceptPage.id}`);
  const draftResult = page.getByTestId(`wiki-result-${draftPage.id}`);
  await expect(conceptResult).toBeVisible();
  await expect(draftResult).toBeVisible();

  await page.getByTestId("wiki-search-type").selectOption("concept");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("type"))
    .toBe("concept");
  await expect(conceptResult).toBeVisible();
  await expect(draftResult).toHaveCount(0);

  await page.getByTestId("wiki-search-status").selectOption("draft");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("status"))
    .toBe("draft");
  await expect(page.getByTestId("wiki-search-browse-empty")).toBeVisible();
  await expect(
    page.getByTestId("wiki-search-browse-empty-clear"),
  ).toBeVisible();

  await page.getByTestId("wiki-search-type").selectOption("all");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("type"))
    .toBeNull();
  await expect(draftResult).toBeVisible();
  await expect(conceptResult).toHaveCount(0);

  await page.getByTestId("wiki-search-course").selectOption("euler");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBe("euler");
  await expect(draftResult).toBeVisible();

  await page.reload();
  await expect(page.getByTestId("wiki-search-course")).toHaveValue("euler");
  await expect(page.getByTestId("wiki-search-status")).toHaveValue("draft");
  await expect(page.getByTestId("wiki-search-type")).toHaveValue("all");
  await expect(draftResult).toBeVisible();

  await page.getByTestId("wiki-search-clear-filters").click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBeNull();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("status"))
    .toBeNull();
  await expect(conceptResult).toBeVisible();
  await expect(draftResult).toBeVisible();
  await expect(page.getByTestId("wiki-search-clear-filters")).toHaveCount(0);
});

test("Wiki search results stay contained and clearing filters restores keyboard focus", async ({
  page,
}) => {
  const longToken =
    "PassageTresLongSansEspace0123456789abcdefghijklmnopqrstuvwxyz".repeat(3);
  const longSource = {
    ...pdfSource,
    id: "long-search-source",
    document_id: "long-search-document",
    title: `Source ${longToken}`,
    filename: `${longToken}.pdf`,
  };
  const longSourceResult = resultFor(
    longSource,
    12,
    [0.1, 0.2, 0.8, 0.4],
    `Un <mark>passage</mark> ${longToken}`,
  );
  const longWikiId = `ada.note.${longToken}`;
  const longWikiResult = {
    ...wikiResult,
    result_id: `wiki:${longWikiId}`,
    id: longWikiId,
    title: `Page ${longToken}`,
    path: `ada/notes/${longToken}.md`,
    snippet: `Un <mark>extrait</mark> ${longToken}`,
    citation_anchor: `/wiki/${longWikiId}`,
    citation_url: `http://127.0.0.1:8010/wiki/${longWikiId}`,
  };
  const searchUrl = "/wiki?q=r%C3%A9cursivit%C3%A9&course=ada";

  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/wiki\/lint(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: {
        findings: [],
        counts: { error: 0, warning: 0 },
        checked_at: "2026-12-24T10:00:00Z",
      },
    });
  });
  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({ json: { query: "", items: [] } });
  });
  await page.route(/\/api\/search(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: {
        query: "récursivité",
        degraded: true,
        degraded_reason: "embedding.router_unreachable",
        degraded_error: {
          code: "embedding.router_unreachable",
          message: "The embedding provider is unreachable.",
          details: {},
        },
        embedding_model: "openai/text-embedding-3-small",
        items: [longSourceResult, longWikiResult],
      },
    });
  });

  async function expectSearchContained(label: string, width: number) {
    await page.setViewportSize({ width, height: width > 800 ? 900 : 844 });
    await page.goto(searchUrl);
    await expect(page.getByTestId("wiki-search-wiki-group")).toBeVisible();
    await expect(page.getByTestId("wiki-search-source-group")).toBeVisible();
    await expect(page.getByTestId("wiki-search-degraded")).toBeVisible();

    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(metrics.scrollWidth, `${label}: page scrollWidth`).toBeLessThanOrEqual(
      metrics.clientWidth,
    );

    for (const testId of [
      "wiki-search-panel",
      `wiki-search-source-${longSourceResult.chunk_id}`,
      `wiki-search-wiki-${longWikiResult.id}`,
      "wiki-search-degraded",
    ]) {
      const report = await page.getByTestId(testId).evaluate((element) => {
        const rect = element.getBoundingClientRect();
        return {
          left: rect.left,
          right: rect.right,
          clientWidth: element.clientWidth,
          scrollWidth: element.scrollWidth,
          viewportWidth: document.documentElement.clientWidth,
        };
      });
      expect(report.left, `${label}: ${testId} left`).toBeGreaterThanOrEqual(-1);
      expect(report.right, `${label}: ${testId} right`).toBeLessThanOrEqual(
        report.viewportWidth + 1,
      );
      expect(
        report.scrollWidth,
        `${label}: ${testId} content width`,
      ).toBeLessThanOrEqual(report.clientWidth + 1);
    }

    for (const testId of [
      `wiki-search-source-link-${longSourceResult.chunk_id}`,
      `wiki-search-source-snippet-${longSourceResult.chunk_id}`,
      `wiki-search-wiki-link-${longWikiResult.id}`,
      `wiki-search-wiki-snippet-${longWikiResult.id}`,
    ]) {
      const overflow = await page
        .getByTestId(testId)
        .evaluate((element) => element.scrollWidth - element.clientWidth);
      expect(overflow, `${label}: ${testId} overflow`).toBeLessThanOrEqual(1);
    }
  }

  await expectSearchContained("English desktop", 1280);
  await expectSearchContained("English mobile", 390);
  await expect(
    page.getByRole("search", { name: "Search the wiki and sources" }),
  ).toBeVisible();
  await expect(page.getByLabel("Search terms")).toHaveValue("récursivité");
  await expect(page.getByLabel("Tutor")).toHaveValue("ada");

  const clearFilters = page.getByTestId("wiki-search-clear-filters");
  await clearFilters.focus();
  await expect(clearFilters).toBeFocused();
  await page.keyboard.press("Enter");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBeNull();
  await expect(clearFilters).toHaveCount(0);
  await expect(page.getByTestId("wiki-search")).toBeFocused();

  await useFrench(page);
  await expectSearchContained("French mobile", 390);
  await expect(
    page.getByRole("search", { name: "Rechercher dans le wiki et les sources" }),
  ).toBeVisible();
  await expect(page.getByLabel("Termes de recherche")).toHaveValue(
    "récursivité",
  );
  await expect(page.getByLabel("Tuteur")).toHaveValue("ada");
  await expectSearchContained("French desktop", 1280);
});
