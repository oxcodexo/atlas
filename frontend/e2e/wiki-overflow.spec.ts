import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const longPath =
  "https://example.com/very/long/reference/path/with/a/very/long/file-name-that-must-wrap-inside-the-reading-card.pdf";
const longInlineCode =
  "constVeryLongIdentifierWithoutAnyNaturalBreakPoints_0123456789_abcdefghijklmnopqrstuvwxyz";
const longWord = "Supercalifragilisticexpialidocious".repeat(5);
const longCodeLine = `console.log("${"wide-code-fragment-".repeat(18)}");`;

const wideMarkdown = [
  "# Wide content",
  "",
  `A paragraph with [a long URL](${longPath}) and inline code \`${longInlineCode}\` and a long word ${longWord}.`,
  "",
  "```ts",
  longCodeLine,
  "```",
  "",
  "| Reference | Institution | CourseCode | Assessment | Verification | Documentation | Publication | Provenance |",
  "| --- | --- | --- | --- | --- | --- | --- | --- |",
  "| AtlasWideTableReferenceAlpha00000123456789 | Official handbook | AtlasWideTableCourseCodeAlpha000001234567 | Verified | Dense generated source table row with a normal sentence | Curriculum documentation | 2026 | official |",
  "| AtlasWideTableReferenceBeta00000987654321 | Lecture notes | AtlasWideTableCourseCodeBeta000009876543 | Pending | Another row that keeps the table wide on every viewport | Student notes | 2026 | student |",
].join("\n");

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

async function expectNoPageOverflow(page: Page, label: string) {
  const metrics = await page.evaluate(() => {
    const doc = document.documentElement;
    return {
      clientWidth: doc.clientWidth,
      scrollWidth: doc.scrollWidth,
      bodyScrollWidth: document.body.scrollWidth,
    };
  });
  expect(
    metrics.scrollWidth,
    `${label}: document scrollWidth should not exceed clientWidth`,
  ).toBeLessThanOrEqual(metrics.clientWidth);
  expect(
    metrics.bodyScrollWidth,
    `${label}: body scrollWidth should not exceed clientWidth`,
  ).toBeLessThanOrEqual(metrics.clientWidth);
}

async function expectTopLevelSectionsWithinViewport(page: Page, label: string) {
  const sections = await page.getByTestId("wiki-page").evaluate((root) => {
    const doc = document.documentElement;
    return [...root.children].map((element) => {
      const rect = element.getBoundingClientRect();
      return {
        tag: element.tagName,
        testId: element.getAttribute("data-testid"),
        left: rect.left,
        right: rect.right,
        viewportWidth: doc.clientWidth,
      };
    });
  });
  expect(sections.length).toBeGreaterThan(0);
  for (const section of sections) {
    const name = `${label} ${section.tag}${section.testId ? `[${section.testId}]` : ""}`;
    expect(section.left, `${name} starts inside the viewport`).toBeGreaterThanOrEqual(0);
    expect(
      section.right,
      `${name} ends inside the viewport`,
    ).toBeLessThanOrEqual(section.viewportWidth + 1);
  }
}

async function expectWideContentContained(page: Page, label: string) {
  await expect(page.locator(".wiki-markdown")).toBeVisible();
  await expectNoPageOverflow(page, label);
  await expectTopLevelSectionsWithinViewport(page, label);

  const tableScroll = page.getByTestId("wiki-table-scroll");
  await expect(tableScroll).toBeVisible();
  const tableMetrics = await tableScroll.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    const markdown = element.closest(".wiki-markdown");
    const markdownRect = markdown?.getBoundingClientRect();
    return {
      left: rect.left,
      right: rect.right,
      width: rect.width,
      markdownRight: markdownRect?.right ?? 0,
      markdownWidth: markdownRect?.width ?? 0,
      viewportWidth: document.documentElement.clientWidth,
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
      clientHeight: element.clientHeight,
      scrollHeight: element.scrollHeight,
    };
  });
  expect(tableMetrics.left, `${label}: table container starts in viewport`).toBeGreaterThanOrEqual(0);
  expect(tableMetrics.right, `${label}: table container ends in viewport`).toBeLessThanOrEqual(
    tableMetrics.viewportWidth + 1,
  );
  expect(
    tableMetrics.right,
    `${label}: table container stays inside the reading card`,
  ).toBeLessThanOrEqual(tableMetrics.markdownRight + 1);
  expect(
    tableMetrics.width,
    `${label}: table container stays inside the reading card width`,
  ).toBeLessThanOrEqual(tableMetrics.markdownWidth + 1);
  expect(
    tableMetrics.scrollWidth,
    `${label}: table should be wider than its bounded container`,
  ).toBeGreaterThan(tableMetrics.clientWidth);
  expect(
    tableMetrics.scrollHeight,
    `${label}: table should not be clipped vertically`,
  ).toBeLessThanOrEqual(tableMetrics.clientHeight + 1);
  const tableScrollLeft = await tableScroll.evaluate((element) => {
    element.scrollLeft = 120;
    return element.scrollLeft;
  });
  expect(
    tableScrollLeft,
    `${label}: table container scrolls horizontally`,
  ).toBeGreaterThan(0);
  await tableScroll.evaluate((element) => {
    element.scrollLeft = 0;
  });

  const pre = page.locator(".wiki-markdown pre");
  await expect(pre).toHaveCount(1);
  const preMetrics = await pre.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    return {
      left: rect.left,
      right: rect.right,
      viewportWidth: document.documentElement.clientWidth,
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
    };
  });
  expect(preMetrics.left, `${label}: code block starts in viewport`).toBeGreaterThanOrEqual(0);
  expect(preMetrics.right, `${label}: code block ends in viewport`).toBeLessThanOrEqual(
    preMetrics.viewportWidth + 1,
  );
  expect(
    preMetrics.scrollWidth,
    `${label}: code block scrolls internally`,
  ).toBeGreaterThan(preMetrics.clientWidth);
  const preScrollLeft = await pre.evaluate((element) => {
    element.scrollLeft = 100;
    return element.scrollLeft;
  });
  expect(preScrollLeft, `${label}: code block is horizontally scrollable`).toBeGreaterThan(0);

  const paragraphs = await page.locator(".wiki-markdown > p").evaluateAll((elements) =>
    elements.map((element) => {
      const rect = element.getBoundingClientRect();
      return {
        left: rect.left,
        right: rect.right,
        viewportWidth: document.documentElement.clientWidth,
        clientWidth: element.clientWidth,
        scrollWidth: element.scrollWidth,
      };
    }),
  );
  expect(paragraphs.length).toBeGreaterThanOrEqual(1);
  for (const paragraph of paragraphs) {
    expect(paragraph.left).toBeGreaterThanOrEqual(0);
    expect(paragraph.right).toBeLessThanOrEqual(paragraph.viewportWidth + 1);
    expect(
      paragraph.scrollWidth,
      `${label}: long prose, URLs, and inline code should wrap inside the card`,
    ).toBeLessThanOrEqual(paragraph.clientWidth + 1);
  }
}

test("wide Markdown tables and long content stay inside the wiki page viewport", async ({
  page,
}) => {
  const suffix = Date.now().toString(36);
  const title = `Wide wiki page ${suffix}`;

  await signIn(page);
  await useEnglish(page);

  await page.goto("/wiki");
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await page.getByTestId("wiki-new-note-button").click();
  await page.getByTestId("wiki-title").fill(title);
  await page.getByTestId("wiki-body").fill(wideMarkdown);
  await page.getByTestId("wiki-create-submit").click();
  await expect(page).toHaveURL(/\/wiki\/ada\.note\./);
  await expect(page.getByTestId("wiki-page-title")).toHaveText(title);

  for (const viewport of [
    { name: "desktop", width: 1280, height: 900 },
    { name: "mobile", width: 390, height: 844 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await expectWideContentContained(page, viewport.name);
  }

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByTestId("wiki-edit").click();
  await page
    .getByTestId("wiki-body-input")
    .fill(`${wideMarkdown}\n\nUpdated prose that still wraps inside the card.`);
  await page.getByTestId("wiki-save").click();
  await expect(page.getByTestId("wiki-notice")).toBeVisible();
  await expect(page.getByTestId("wiki-write-lint")).toBeVisible();
  for (const viewport of [
    { name: "desktop after save", width: 1280, height: 900 },
    { name: "mobile after save", width: 390, height: 844 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await expectNoPageOverflow(page, viewport.name);
    await expectTopLevelSectionsWithinViewport(page, viewport.name);
    await expect(page.getByTestId("wiki-notice")).toBeVisible();
    await expect(page.getByTestId("wiki-write-lint")).toBeVisible();
    await expect(page.getByTestId("wiki-history")).toBeVisible();
  }

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.getByTestId("wiki-approve").click();
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
  for (const viewport of [
    { name: "desktop after approve", width: 1280, height: 900 },
    { name: "mobile after approve", width: 390, height: 844 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await expectNoPageOverflow(page, viewport.name);
    await expectTopLevelSectionsWithinViewport(page, viewport.name);
    await expect(page.getByTestId("wiki-notice")).toBeVisible();
    await expect(page.getByTestId("wiki-write-lint")).toBeVisible();
  }
});

test("keeps wiki header, notices, evidence, and history sections within the viewport", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const pageId = "shannon.source.overflow-sections";
  const timestamp = "2026-12-24T10:00:00Z";
  const detail = {
    id: pageId,
    course: "shannon",
    type: "source",
    title: `Source page with ${longInlineCode}`,
    origin: "official",
    ai_generated: false,
    status: "approved",
    path: `shannon/sources/${longInlineCode}/nested/${longInlineCode}.md`,
    snippet: "",
    score: 0,
    body: wideMarkdown,
    editable: false,
    links: {},
    deleted_links: [],
    frontmatter: {},
    reviewed_by: `Reviewer ${longInlineCode}`,
    reviewed_at: timestamp,
    sources: [],
    concepts: [],
    tags: [],
    aliases: [],
    created_at: timestamp,
    updated_at: timestamp,
  };

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/(?:history|evidence))?(?:\?.*)?$/,
    async (route) => {
      const url = new URL(route.request().url());
      const suffix = url.pathname
        .slice(`/api/wiki/pages/${encodeURIComponent(pageId)}`.length)
        .replace(/^\//, "");
      if (suffix === "history") {
        await route.fulfill({
          json: {
            items: [
              {
                commit: "a".repeat(40),
                short_commit: "aaaaaaa",
                author: `Author ${longWord}`,
                created_at: timestamp,
                subject: `History subject with ${longInlineCode}`,
                message: "Commit body",
                action: "update",
                status: "approved",
              },
            ],
          },
        });
        return;
      }
      if (suffix === "evidence") {
        await route.fulfill({
          json: {
            page_id: pageId,
            items: [
              {
                source_id: "overflow-source",
                page: 12,
                quote: `Evidence quote with ${longInlineCode} and a long URL ${longPath}`,
                bbox: [0, 0, 1, 1],
                resolved: true,
                issues: [],
                citation_anchor: "/sources/overflow-source?page=12",
                citation_url: null,
                source: {
                  id: "overflow-source",
                  course: "shannon",
                  kind: "slides",
                  title: `Source title with ${longInlineCode}`,
                  filename: "overflow.pdf",
                  version: 2,
                  status: "ready",
                },
                source_page_id: "overflow-source-page",
              },
            ],
            summary: {
              total: 1,
              resolved: 1,
              broken: 0,
              missing_evidence: false,
              requires_evidence: true,
              uncited_pages: [],
            },
            checked_at: timestamp,
          },
        });
        return;
      }
      if (suffix) {
        await route.continue();
        return;
      }
      await route.fulfill({ json: { page: detail } });
    },
  );

  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toContainText(
    "Source page with",
  );
  await expect(page.getByTestId("wiki-source-managed")).toBeVisible();
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
  await expect(page.getByTestId("wiki-evidence")).toBeVisible();
  await expect(page.getByTestId("wiki-history")).toBeVisible();

  for (const viewport of [
    { name: "desktop", width: 1280, height: 900 },
    { name: "mobile", width: 390, height: 844 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await expectNoPageOverflow(page, viewport.name);
    await expectTopLevelSectionsWithinViewport(page, viewport.name);

    const sectionSelectors = [
      "header",
      "[data-testid='wiki-source-managed']",
      "[data-testid='wiki-readonly']",
      "[data-testid='wiki-evidence']",
      "[data-testid='wiki-history']",
    ];
    const sectionWidths = await page.evaluate((selectors) => {
      const viewportWidth = document.documentElement.clientWidth;
      return selectors.flatMap((selector) => {
        const element = document.querySelector(selector);
        if (!element) {
          return [];
        }
        const rect = element.getBoundingClientRect();
        return [
          {
            selector,
            left: rect.left,
            right: rect.right,
            clientWidth: element.clientWidth,
            scrollWidth: element.scrollWidth,
            viewportWidth,
          },
        ];
      });
    }, sectionSelectors);
    expect(
      sectionWidths.map((section) => section.selector),
      `${viewport.name}: all wiki sections are rendered`,
    ).toEqual(sectionSelectors);
    for (const section of sectionWidths) {
      expect(
        section.left,
        `${viewport.name}: ${section.selector} left`,
      ).toBeGreaterThanOrEqual(0);
      expect(
        section.right,
        `${viewport.name}: ${section.selector} right`,
      ).toBeLessThanOrEqual(section.viewportWidth + 1);
      expect(
        section.scrollWidth,
        `${viewport.name}: ${section.selector} content wraps inside its box`,
      ).toBeLessThanOrEqual(section.clientWidth + 1);
    }
  }
});
