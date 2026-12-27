import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-24T10:00:00Z";

const longInlineCode =
  "constVeryLongIdentifierWithoutAnyNaturalBreakPoints_0123456789_abcdefghijklmnopqrstuvwxyz";
const longPath =
  "https://example.com/very/long/reference/path/with/a/very/long/file-name-that-must-wrap-inside-the-reading-card.pdf";
const longWord = "Supercalifragilisticexpialidocious".repeat(4);

const wideMarkdown = [
  "# Wide content",
  "",
  `A paragraph with [a long URL](${longPath}) and inline code \`${longInlineCode}\` and a long word ${longWord}.`,
  "",
  "```ts",
  `console.log("${"wide-code-fragment-".repeat(18)}");`,
  "```",
  "",
  "| Reference | Institution | CourseCode | Assessment | Verification | Documentation | Publication | Provenance |",
  "| --- | --- | --- | --- | --- | --- | --- | --- |",
  "| AtlasWideTableReferenceAlpha00000123456789 | Official handbook | AtlasWideTableCourseCodeAlpha000001234567 | Verified | Dense generated source table row with a normal sentence | Curriculum documentation | 2026 | official |",
  "| AtlasWideTableReferenceBeta00000987654321 | Lecture notes | AtlasWideTableCourseCodeBeta000009876543 | Pending | Another row that keeps the table wide on every viewport | Student notes | 2026 | student |",
].join("\n");

function basePage(id: string) {
  return {
    id,
    course: "ada",
    type: "note",
    title: "Staged edit note",
    origin: "student",
    ai_generated: false,
    status: "draft",
    path: "ada/notes/staged.md",
    snippet: "",
    score: 0,
    body: "# Body\n\nOriginal prose.",
    editable: true,
    links: {} as Record<string, string>,
    deleted_links: [] as string[],
    frontmatter: {} as Record<string, unknown>,
    reviewed_by: null as string | null,
    reviewed_at: null as string | null,
    sources: [] as unknown[],
    concepts: [] as string[],
    tags: [] as string[],
    aliases: [] as string[],
    created_at: timestamp,
    updated_at: timestamp,
  };
}

function baseHistory() {
  return {
    commit: "a".repeat(40),
    short_commit: "aaaaaaa",
    author: "student",
    created_at: timestamp,
    subject: "Initial revision",
    message: "Initial revision",
    action: "create",
    status: "draft" as string | null,
  };
}

function cleanLint() {
  return {
    findings: [] as unknown[],
    counts: { error: 0, warning: 0 },
    checked_at: timestamp,
  };
}

function evidenceReport(pageId: string) {
  return {
    page_id: pageId,
    items: [] as unknown[],
    summary: {
      total: 0,
      resolved: 0,
      broken: 0,
      missing_evidence: false,
      requires_evidence: false,
      uncited_pages: [] as number[],
    },
    checked_at: timestamp,
  };
}

function wikiPageRouteParts(
  pathname: string,
): { id: string; suffix: string | null } | null {
  const match = pathname.match(/^\/api\/wiki\/pages\/([^/]+)(?:\/([^/]+))?$/);
  if (!match) {
    return null;
  }
  return { id: decodeURIComponent(match[1]), suffix: match[2] ?? null };
}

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
  }
  await expect(page.getByRole("heading", { name: "Paramètres" })).toBeVisible();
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

test("wiki edit and propose forms keep focus, offer cancel, and expose labelled sections", async ({
  page,
}) => {
  const pageId = "ada.note.audit-edit";
  const writes: Array<{ method: string; body: unknown }> = [];
  let current = {
    ...basePage(pageId),
    title: "Staged edit note",
  };
  const historyItems = [baseHistory()];

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "PUT" && !parts.suffix) {
        const body = request.postDataJSON() as {
          title?: string;
          body?: string;
          tags?: string[];
          concepts?: string[];
        };
        writes.push({ method: "PUT", body });
        current = {
          ...current,
          title: body.title ?? current.title,
          body: body.body ?? current.body,
          tags: body.tags ?? current.tags,
          concepts: body.concepts ?? current.concepts,
        };
        await route.fulfill({
          json: {
            page: current,
            lint: {
              findings: [
                {
                  code: "wiki.lint.stale_draft",
                  severity: "warning",
                  page_id: null,
                  path: "ada/notes/staged.md",
                  message: "Draft is stale.",
                  details: {},
                },
              ],
              counts: { error: 0, warning: 1 },
              checked_at: timestamp,
            },
            commit: "d".repeat(40),
          },
        });
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: current } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: historyItems } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidenceReport(pageId) });
        return;
      }
      await route.continue();
    },
  );

  await signIn(page);
  await useEnglish(page);
  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toHaveText("Staged edit note");
  await expect(page.getByRole("region", { name: "History" })).toBeVisible();

  const editButton = page.getByTestId("wiki-edit");
  await editButton.click();
  await expect(page.getByRole("region", { name: "Edit note" })).toBeVisible();
  await expect(page.getByTestId("wiki-title-input")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("wiki-title-input")).toHaveCount(0);
  await expect(editButton).toBeFocused();

  await editButton.click();
  await expect(page.getByTestId("wiki-title-input")).toBeFocused();
  await page.getByTestId("wiki-edit-cancel").click();
  await expect(page.getByTestId("wiki-title-input")).toHaveCount(0);
  await expect(editButton).toBeFocused();

  await editButton.click();
  await page.getByTestId("wiki-title-input").fill("Staged edit note v2");
  await page.getByTestId("wiki-body-input").fill("# Updated\n\nUpdated prose.");
  await page.getByTestId("wiki-save").click();
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Staged edit note v2",
  );
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Note updated and committed to Git.",
  );
  await expect(page.getByRole("region", { name: "Lint for this write" })).toBeVisible();
  await expect(page.getByTestId("wiki-write-lint")).toContainText(
    "0 errors · 1 warnings",
  );
  await expect(page.getByTestId("wiki-edit")).toBeFocused();
  expect(writes).toHaveLength(1);
});

test("wiki propose change form focuses, cancels, and submits to review", async ({
  page,
}) => {
  const pageId = "ada.note.audit-propose";
  const approved = {
    ...basePage(pageId),
    title: "Approved audit note",
    status: "approved",
    editable: false,
    body: "# Approved\n\nApproved prose.",
  };
  const submissions: unknown[] = [];

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: approved } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: [baseHistory()] } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidenceReport(pageId) });
        return;
      }
      await route.continue();
    },
  );
  await page.route(/\/api\/review\/items(?:\?.*)?$/, async (route) => {
    const request = route.request();
    if (request.method() === "POST") {
      submissions.push(request.postDataJSON());
      await route.fulfill({ json: { item: { id: "review-audit-1" } } });
      return;
    }
    await route.continue();
  });

  await signIn(page);
  await useEnglish(page);
  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toHaveText("Approved audit note");
  await expect(page.getByTestId("wiki-edit")).toHaveCount(0);
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();

  const proposeButton = page.getByTestId("wiki-propose");
  await proposeButton.click();
  await expect(
    page.getByRole("region", { name: "Propose change" }),
  ).toBeVisible();
  await expect(page.getByTestId("wiki-title-input")).toBeFocused();
  await expect(page.getByTestId("wiki-propose")).toContainText(
    "Cancel proposal",
  );
  await page.getByTestId("wiki-proposal-cancel").click();
  await expect(page.getByTestId("wiki-title-input")).toHaveCount(0);
  await expect(proposeButton).toBeFocused();

  await proposeButton.click();
  await expect(page.getByTestId("wiki-title-input")).toBeFocused();
  await page
    .getByTestId("wiki-body-input")
    .fill("# Proposed\n\nProposed prose.");
  await page.getByTestId("wiki-proposal-submit").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Proposal submitted to the review queue.",
  );
  await expect(page.getByTestId("wiki-title-input")).toHaveCount(0);
  await expect(page.locator(".wiki-markdown")).toContainText("Approved prose.");
  await expect(page.locator(".wiki-markdown")).not.toContainText(
    "Proposed prose.",
  );
  await expect(proposeButton).toBeFocused();
  expect(submissions).toHaveLength(1);
  expect(submissions[0]).toMatchObject({
    kind: "wiki_page",
    target_id: pageId,
    proposal: { body: "# Proposed\n\nProposed prose." },
  });
});

test("wiki revert uses a labelled confirmation dialog with focus restoration", async ({
  page,
}) => {
  const pageId = "ada.note.audit-revert";
  const restoredCommit = "a".repeat(40);
  const commitLabel = restoredCommit.slice(0, 8);
  let current = {
    ...basePage(pageId),
    title: "Revert audit note",
    body: "# Current\n\nCurrent prose.",
  };
  let historyItems = [
    {
      ...baseHistory(),
      commit: "e".repeat(40),
      short_commit: "eeeeeee",
      subject: "Current revision",
    },
    {
      ...baseHistory(),
      commit: restoredCommit,
      short_commit: "aaaaaaa",
      subject: "Earlier revision",
    },
  ];
  const reverts: unknown[] = [];

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "POST" && parts.suffix === "revert") {
        const body = request.postDataJSON() as { commit: string };
        reverts.push(body);
        current = {
          ...current,
          body: "# Restored\n\nRestored prose.",
        };
        historyItems = [
          {
            ...baseHistory(),
            commit: "f".repeat(40),
            short_commit: "fffffff",
            subject: "Revert Earlier revision",
            action: "revert",
          },
          ...historyItems,
        ];
        await route.fulfill({
          json: {
            page: current,
            lint: cleanLint(),
            commit: "f".repeat(40),
          },
        });
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: current } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: historyItems } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidenceReport(pageId) });
        return;
      }
      await route.continue();
    },
  );

  await signIn(page);
  await useEnglish(page);
  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toHaveText("Revert audit note");

  const revertButton = page.getByTestId("wiki-revert-aaaaaaa");
  await expect(revertButton).toBeVisible();
  await revertButton.click();

  const dialog = page.getByTestId("wiki-revert-dialog");
  await expect(dialog).toBeVisible();
  await expect(
    page.getByRole("alertdialog", {
      name: `Restore the page to commit ${commitLabel}?`,
    }),
  ).toBeVisible();
  await expect(dialog).toContainText("committed to Git");
  await expect(dialog.getByTestId("wiki-revert-cancel")).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(revertButton).toBeFocused();

  await revertButton.click();
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("wiki-revert-cancel").click();
  await expect(dialog).toHaveCount(0);
  await expect(revertButton).toBeFocused();
  expect(reverts).toHaveLength(0);

  await revertButton.click();
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("wiki-revert-confirm").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Page restored and committed to Git.",
  );
  await expect(page.locator(".wiki-markdown")).toContainText("Restored prose.");
  await expect(dialog).toHaveCount(0);
  expect(reverts).toEqual([{ commit: restoredCommit }]);
});

test("wiki delete impact dialog wraps long content in French at mobile width", async ({
  page,
}) => {
  const pageId = "shannon.concept.audit-delete";
  const title = `Page à supprimer ${longInlineCode}`;
  const pageData = {
    ...basePage(pageId),
    course: "shannon",
    type: "concept",
    title,
    status: "approved",
    editable: false,
    path: `shannon/concepts/${longInlineCode}.md`,
    body: `# ${title}\n\nContenu.`,
  };
  const incomingId = "shannon.note.long-linker";
  const impact = {
    page: {
      id: pageId,
      course: "shannon",
      type: "concept",
      title,
      origin: "student",
      ai_generated: false,
      status: "approved",
      path: pageData.path,
      snippet: "",
      score: 0,
    },
    incoming_links: [
      {
        id: incomingId,
        title: `Page liée ${longInlineCode}`,
        path: `shannon/notes/${longInlineCode}/nested/${longInlineCode}.md`,
        course: "shannon",
        type: "note",
        status: "approved",
        targets: [pageId, `shannon.concept.extra-${longInlineCode}`],
      },
    ],
    pending_reviews: [
      {
        id: "review-1",
        kind: "wiki_page",
        target_id: pageId,
        course: "shannon",
        tier: "exam-critical",
        status: "pending",
        title: `Proposition en attente ${longInlineCode}`,
        requester: `student-${longWord}`,
        assignee: null,
        reason: `Raison très longue ${longWord}`,
        created_at: timestamp,
      },
    ],
  };

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: pageData } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: [baseHistory()] } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidenceReport(pageId) });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "delete-impact") {
        await route.fulfill({ json: impact });
        return;
      }
      await route.continue();
    },
  );

  await signIn(page);
  let switchedToFrench = false;
  try {
    await useFrench(page);
    switchedToFrench = true;
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/wiki/${pageId}`);
    await expect(page.getByTestId("wiki-page-title")).toContainText(
      "Page à supprimer",
    );
    await page.getByTestId("theme-menu").click();
    await page.getByTestId("theme-dark").click();
    await expect(page.locator("html")).toHaveClass(/dark/);

    const deleteButton = page.getByTestId("wiki-delete");
    await expect(deleteButton).toContainText("Supprimer la page");
    await deleteButton.click();
    const dialog = page.getByTestId("wiki-delete-dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText("Supprimer «");
    await expect(dialog.getByTestId("wiki-delete-cancel")).toBeFocused();
    await expect(
      dialog.getByTestId(`wiki-delete-incoming-${incomingId}`),
    ).toContainText("Page liée");
    await expect(
      dialog.getByTestId("wiki-delete-pending-review-1"),
    ).toContainText("Proposition en attente");

    const box = await dialog.boundingBox();
    expect(box).not.toBeNull();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
    const metrics = await dialog.evaluate((element) => {
      const viewportWidth = document.documentElement.clientWidth;
      const rect = element.getBoundingClientRect();
      const targets = Array.from(
        element.querySelectorAll(
          '[data-testid="wiki-delete-consequences"], [data-testid^="wiki-delete-incoming-"], [data-testid^="wiki-delete-pending-"]',
        ),
      ).map((child) => {
        const childRect = child.getBoundingClientRect();
        return {
          testId: child.getAttribute("data-testid"),
          scrollWidth: child.scrollWidth,
          clientWidth: child.clientWidth,
          left: childRect.left,
          right: childRect.right,
        };
      });
      return {
        scrollWidth: element.scrollWidth,
        clientWidth: element.clientWidth,
        left: rect.left,
        right: rect.right,
        viewportWidth,
        docScrollWidth: document.documentElement.scrollWidth,
        targets,
      };
    });
    expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth + 1);
    expect(metrics.left).toBeGreaterThanOrEqual(0);
    expect(metrics.right).toBeLessThanOrEqual(metrics.viewportWidth + 1);
    expect(metrics.docScrollWidth).toBeLessThanOrEqual(metrics.viewportWidth);
    expect(metrics.targets.length).toBeGreaterThanOrEqual(3);
    for (const target of metrics.targets) {
      expect(
        target.scrollWidth,
        `${target.testId} should wrap inside the dialog`,
      ).toBeLessThanOrEqual(target.clientWidth + 1);
      expect(target.left).toBeGreaterThanOrEqual(0);
      expect(target.right).toBeLessThanOrEqual(metrics.right + 1);
    }
    await expectNoPageOverflow(page, "french mobile delete dialog");

    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(deleteButton).toBeFocused();
  } finally {
    if (switchedToFrench) {
      await page.setViewportSize({ width: 1280, height: 900 });
      await useEnglish(page);
    }
  }
});

test("wiki evidence, history, and wide markdown regions stay labelled and focusable", async ({
  page,
}) => {
  const pageId = "shannon.source.audit-regions";
  const pageData = {
    ...basePage(pageId),
    course: "shannon",
    type: "source",
    title: `Source page with ${longInlineCode}`,
    origin: "official",
    status: "approved",
    editable: false,
    path: `shannon/sources/${longInlineCode}/nested/${longInlineCode}.md`,
    body: wideMarkdown,
    reviewed_by: `Reviewer ${longInlineCode}`,
    reviewed_at: timestamp,
  };
  const historyItem = {
    ...baseHistory(),
    author: `Author ${longWord}`,
    subject: `History subject with ${longInlineCode}`,
    status: "approved",
  };
  const evidence = {
    page_id: pageId,
    items: [
      {
        source_id: "audit-source",
        page: 12,
        quote: `Evidence quote with ${longInlineCode} and a long URL ${longPath}`,
        bbox: [0, 0, 1, 1],
        resolved: true,
        issues: [],
        citation_anchor: "/sources/audit-source?page=12",
        citation_url: null,
        source: {
          id: "audit-source",
          course: "shannon",
          kind: "slides",
          title: `Source title with ${longInlineCode}`,
          filename: "audit.pdf",
          version: 2,
          status: "ready",
        },
        source_page_id: "audit-source-page",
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
  };

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: pageData } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: [historyItem] } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidence });
        return;
      }
      await route.continue();
    },
  );

  await signIn(page);
  await useEnglish(page);
  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toContainText(
    "Source page with",
  );
  await expect(page.getByTestId("wiki-source-managed")).toBeVisible();
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
  await expect(page.getByTestId("wiki-evidence")).toBeVisible();
  await expect(page.getByTestId("wiki-history")).toBeVisible();
  await expect(page.getByRole("region", { name: "Evidence" })).toBeVisible();
  await expect(page.getByRole("region", { name: "History" })).toBeVisible();

  for (const viewport of [
    { name: "desktop", width: 1280, height: 900 },
    { name: "mobile", width: 390, height: 844 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    await expectNoPageOverflow(page, `${viewport.name} regions`);
    const tableRegion = page.getByRole("region", { name: "Scrollable table" });
    await expect(tableRegion).toBeVisible();
    await tableRegion.focus();
    await expect(tableRegion).toBeFocused();
    const codeRegion = page.getByRole("region", {
      name: "Scrollable code block",
    });
    await expect(codeRegion).toBeVisible();
    await codeRegion.focus();
    await expect(codeRegion).toBeFocused();
  }
});

test("wiki deprecate flow updates status and keeps the notice and actions", async ({
  page,
}) => {
  const pageId = "ada.concept.audit-deprecate";
  let current = {
    ...basePage(pageId),
    type: "concept",
    title: "Deprecate audit concept",
    status: "approved",
    editable: false,
    body: "# Concept\n\nBody.",
  };
  const patches: string[] = [];

  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/[^/?]+)?(?:\?.*)?$/,
    async (route) => {
      const request = route.request();
      const parts = wikiPageRouteParts(new URL(request.url()).pathname);
      if (!parts) {
        await route.continue();
        return;
      }
      if (request.method() === "POST" && parts.suffix === "deprecate") {
        patches.push(request.method());
        current = { ...current, status: "deprecated" };
        await route.fulfill({
          json: { page: current, lint: cleanLint(), commit: "e".repeat(40) },
        });
        return;
      }
      if (request.method() === "GET" && !parts.suffix) {
        await route.fulfill({ json: { page: current } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "history") {
        await route.fulfill({ json: { items: [baseHistory()] } });
        return;
      }
      if (request.method() === "GET" && parts.suffix === "evidence") {
        await route.fulfill({ json: evidenceReport(pageId) });
        return;
      }
      await route.continue();
    },
  );

  await signIn(page);
  await useEnglish(page);
  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Deprecate audit concept",
  );
  await page.getByTestId("wiki-deprecate").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Page deprecated and committed to Git.",
  );
  await expect(page.getByTestId("wiki-status")).toHaveText("Deprecated");
  await expect(page.getByTestId("wiki-edit")).toHaveCount(0);
  await expect(page.getByTestId("wiki-propose")).toHaveCount(0);
  await expect(page.getByTestId("wiki-delete")).toBeVisible();
  expect(patches).toEqual(["POST"]);
});
