import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-21T10:00:00Z";

const conceptPage = {
  id: "ada.concept.recursion",
  course: "ada",
  type: "concept",
  title: "Recursion concept",
  origin: "student",
  ai_generated: false,
  status: "approved",
  path: "ada/concepts/recursion.md",
  snippet: "A recursive function calls itself.",
  score: 1,
};

const draftPage = {
  ...conceptPage,
  id: "euler.note.draft",
  course: "euler",
  type: "note",
  title: "Draft note",
  status: "draft",
  path: "euler/notes/draft.md",
};

const cleanLint = {
  findings: [],
  counts: { error: 0, warning: 0 },
  checked_at: timestamp,
};

const lintWithFindings = {
  findings: [
    {
      code: "wiki.lint.broken_link",
      severity: "error",
      page_id: "ada.note.recursion",
      path: "ada/notes/recursion.md",
      message: "Link target is missing.",
      details: {},
    },
    {
      code: "wiki.lint.orphan",
      severity: "warning",
      page_id: null,
      path: "ada/concepts/orphan.md",
      message: "Page has no incoming links.",
      details: {},
    },
  ],
  counts: { error: 1, warning: 1 },
  checked_at: timestamp,
};

function detailPage(
  id: string,
  overrides: Record<string, unknown> = {},
) {
  return {
    id,
    course: "ada",
    type: "concept",
    title: "Wiki page",
    origin: "student",
    ai_generated: false,
    status: "draft",
    path: "ada/concepts/page.md",
    snippet: "",
    score: 0,
    body: "# Body\n\nContent.",
    editable: true,
    links: {},
    deleted_links: [],
    frontmatter: {},
    reviewed_by: null,
    reviewed_at: null,
    sources: [],
    concepts: [],
    tags: [],
    aliases: [],
    created_at: timestamp,
    updated_at: timestamp,
    ...overrides,
  };
}

type Gate = { release: (() => void) | null };

async function releaseGate(gate: Gate) {
  await expect.poll(() => gate.release !== null).toBeTruthy();
  const release = gate.release;
  if (release) {
    release();
  }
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
    await expect(
      page.getByRole("heading", { name: "Paramètres" }),
    ).toBeVisible();
  }
}

async function mockLint(page: Page, report: unknown = cleanLint) {
  await page.route(/\/api\/wiki\/lint(\?.*)?$/, async (route) => {
    await route.fulfill({ json: report });
  });
}

async function mockWikiPages(
  page: Page,
  pagesById: Record<string, Record<string, unknown>>,
) {
  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/(?:history|evidence))?(?:\?.*)?$/,
    async (route) => {
      const url = new URL(route.request().url());
      const rest = url.pathname.slice("/api/wiki/pages/".length).split("/");
      const id = decodeURIComponent(rest[0]);
      const suffix = rest[1];
      const target = pagesById[id];
      if (!target) {
        await route.fulfill({
          status: 404,
          json: {
            error: {
              code: "wiki.page_not_found",
              message: "The requested wiki page was not found.",
              details: { page_id: id },
            },
          },
        });
        return;
      }
      if (suffix === "history") {
        await route.fulfill({ json: { items: [] } });
        return;
      }
      if (suffix === "evidence") {
        await route.fulfill({
          json: {
            page_id: id,
            items: [],
            summary: {
              total: 0,
              resolved: 0,
              broken: 0,
              missing_evidence: false,
              requires_evidence: false,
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
      await route.fulfill({ json: { page: target } });
    },
  );
}

test("Wiki home opens an accessible New note dialog and creates a note", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockLint(page);

  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: { query: "", items: [conceptPage, draftPage] },
    });
  });

  const createdPage = detailPage("euler.note.recursion-note", {
    course: "euler",
    type: "note",
    title: "Recursion note",
    path: "euler/notes/recursion-note.md",
  });
  await mockWikiPages(page, { [createdPage.id]: createdPage });

  const posted: Record<string, unknown>[] = [];
  await page.route(/\/api\/wiki\/notes$/, async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    posted.push(route.request().postDataJSON() as Record<string, unknown>);
    await route.fulfill({
      status: 201,
      json: { page: createdPage, lint: cleanLint, commit: "abc123" },
    });
  });

  await page.goto("/wiki");
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("wiki-search")).toBeVisible();
  await expect(page.getByTestId("wiki-create")).toHaveCount(0);
  await expect(page.getByTestId("wiki-ai-draft")).toHaveCount(0);

  const newNote = page.getByRole("button", { name: "New note" });
  await expect(page.getByRole("button", { name: "Draft concept" })).toBeVisible();
  await newNote.click();

  const dialog = page.getByRole("dialog", { name: "New note" });
  await expect(dialog).toBeVisible();
  await expect(page.getByTestId("wiki-create")).toBeVisible();
  await expect(dialog).toContainText(
    "Create a Markdown note in a course.",
  );

  await dialog.getByTestId("wiki-create-submit").click();
  await expect(page.getByTestId("wiki-create-error")).toContainText(
    "A title is required.",
  );
  expect(posted).toHaveLength(0);

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);

  await newNote.click();
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("wiki-create-course").selectOption("euler");
  await dialog.getByTestId("wiki-title").fill("Recursion note");
  await dialog
    .getByTestId("wiki-body")
    .fill("# Definition\n\nA function calls itself.");
  await dialog.getByTestId("wiki-create-tags").fill("python, recursion");
  await dialog
    .getByTestId("wiki-create-concepts")
    .fill("euler.concept.recursion, euler.concept.base-case");
  await dialog.getByTestId("wiki-create-submit").click();

  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${createdPage.id}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText("Recursion note");
  expect(posted).toEqual([
    {
      course: "euler",
      title: "Recursion note",
      body: "# Definition\n\nA function calls itself.",
      tags: ["python", "recursion"],
      concepts: ["euler.concept.recursion", "euler.concept.base-case"],
    },
  ]);
});

test("Draft concept dialog validates, submits, and links a saved retryable draft", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockLint(page);

  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: { query: "", items: [conceptPage, draftPage] },
    });
  });

  const generatedPage = detailPage("euler.concept.generated", {
    course: "euler",
    title: "Generated concept",
    path: "euler/concepts/generated.md",
  });
  const savedDraftPage = detailPage("ada.concept.saved-draft", {
    title: "Saved retryable draft",
    path: "ada/concepts/saved-draft.md",
  });
  await mockWikiPages(page, {
    [generatedPage.id]: generatedPage,
    [savedDraftPage.id]: savedDraftPage,
  });

  let mode: "success" | "saved" = "success";
  const posted: Record<string, unknown>[] = [];
  await page.route(/\/api\/wiki\/concepts\/draft$/, async (route) => {
    posted.push(route.request().postDataJSON() as Record<string, unknown>);
    if (mode === "success") {
      await route.fulfill({
        status: 201,
        json: {
          page: generatedPage,
          lint: cleanLint,
          commit: "def456",
          language: "en",
          language_source: "request",
          review_item: {
            id: "review-generated",
            kind: "wiki_page",
            target_id: generatedPage.id,
            title: generatedPage.title,
            course: generatedPage.course,
            tier: "exam-critical",
            status: "pending",
            reason: "AI concept draft",
            proposal: {},
            created_at: timestamp,
            updated_at: timestamp,
          },
        },
      });
      return;
    }
    await route.fulfill({
      status: 502,
      json: {
        error: {
          code: "drafting.router_error",
          message: "The drafting call failed.",
          details: {
            page_id: savedDraftPage.id,
            draft_saved: true,
            retryable: true,
          },
        },
      },
    });
  });

  await page.goto("/wiki");
  const trigger = page.getByRole("button", { name: "Draft concept" });
  await trigger.click();
  const dialog = page.getByRole("dialog", {
    name: "Draft a concept with AI",
  });
  await expect(dialog).toBeVisible();
  await expect(page.getByTestId("wiki-ai-draft")).toBeVisible();

  await dialog.getByTestId("wiki-draft-submit").click();
  await expect(page.getByTestId("wiki-draft-error")).toContainText(
    "Enter a topic before drafting.",
  );
  expect(posted).toHaveLength(0);

  await dialog.getByTestId("wiki-draft-cancel").click();
  await expect(dialog).toHaveCount(0);

  await trigger.click();
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("wiki-draft-course").selectOption("euler");
  await dialog.getByTestId("wiki-draft-topic").fill("Recursion");
  await dialog.getByTestId("wiki-draft-language").selectOption("en");
  await dialog.getByTestId("wiki-draft-exam-critical").check();
  await dialog.getByTestId("wiki-draft-submit").click();

  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${generatedPage.id}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Generated concept",
  );
  expect(posted[0]).toEqual({
    course: "euler",
    topic: "Recursion",
    language: "en",
    exam_critical: true,
  });

  mode = "saved";
  await page.goto("/wiki");
  await trigger.click();
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("wiki-draft-topic").fill("Recursion again");
  await dialog.getByTestId("wiki-draft-submit").click();

  await expect(page.getByTestId("wiki-draft-error")).toContainText(
    "The drafting call failed. The draft request was saved; retry when the router is healthy.",
  );
  expect(posted[1]).toEqual({
    course: "ada",
    topic: "Recursion again",
    exam_critical: false,
  });
  const saved = page.getByTestId("wiki-draft-saved");
  await expect(saved).toContainText("A retryable draft was saved.");
  const savedLink = saved.getByRole("link", { name: "Open the saved draft" });
  await expect(savedLink).toHaveAttribute(
    "href",
    `/wiki/${savedDraftPage.id}`,
  );

  await savedLink.click();
  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${savedDraftPage.id}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Saved retryable draft",
  );
});

test("Wiki lint stays compact, expands findings, and refreshes with loading and errors", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const initialGate: Gate = { release: null };
  const refreshGate: Gate = { release: null };
  let lintCalls = 0;

  await page.route(/\/api\/wiki\/lint(\?.*)?$/, async (route) => {
    lintCalls += 1;
    if (lintCalls === 1) {
      await new Promise<void>((resolve) => {
        initialGate.release = resolve;
      });
      await route.fulfill({ json: lintWithFindings });
      return;
    }
    if (lintCalls === 2) {
      await new Promise<void>((resolve) => {
        refreshGate.release = resolve;
      });
      await route.fulfill({ json: cleanLint });
      return;
    }
    await route.fulfill({
      status: 500,
      json: {
        error: { code: "http.error", message: "Lint unavailable." },
      },
    });
  });

  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: { query: "", items: [conceptPage, draftPage] },
    });
  });

  await page.goto("/wiki");
  await expect(page.getByTestId("wiki-lint-loading")).toBeVisible();
  await releaseGate(initialGate);

  await expect(page.getByTestId("wiki-lint-status")).toHaveText(
    "1 errors · 1 warnings",
  );
  await expect(page.getByTestId("wiki-lint-summary")).toContainText(
    "1 errors · 1 warnings",
  );
  await expect(page.getByTestId("wiki-lint-details")).toHaveCount(0);

  const toggle = page.getByTestId("wiki-lint-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(toggle).toContainText("Show details");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toContainText("Hide details");

  const firstFinding = page.getByTestId("wiki-lint-finding-0");
  await expect(firstFinding).toContainText("Error");
  await expect(firstFinding).toContainText("Broken link");
  await expect(firstFinding).toContainText("Link target is missing.");
  await expect(page.getByTestId("wiki-lint-finding-link-0")).toHaveAttribute(
    "href",
    "/wiki/ada.note.recursion",
  );

  const secondFinding = page.getByTestId("wiki-lint-finding-1");
  await expect(secondFinding).toContainText("Warning");
  await expect(secondFinding).toContainText("Orphan page");
  await expect(secondFinding).toContainText("ada/concepts/orphan.md");
  await expect(secondFinding).toContainText("Page has no incoming links.");

  await toggle.click();
  await expect(page.getByTestId("wiki-lint-details")).toHaveCount(0);
  await toggle.click();
  await expect(page.getByTestId("wiki-lint-details")).toBeVisible();

  await page.getByTestId("wiki-lint-run").click();
  await expect(page.getByTestId("wiki-lint-run")).toHaveAttribute(
    "aria-busy",
    "true",
  );
  await releaseGate(refreshGate);

  await expect(page.getByTestId("wiki-lint-status")).toHaveText(
    "No lint findings.",
  );
  await expect(page.getByTestId("wiki-lint-clean")).toBeVisible();
  await expect(page.getByTestId("wiki-lint-toggle")).toHaveCount(0);
  await expect(page.getByTestId("wiki-lint-details")).toHaveCount(0);

  await page.getByTestId("wiki-lint-run").click();
  await expect(page.getByTestId("wiki-lint-error")).toContainText(
    "The request failed.",
  );
  await expect(page.getByTestId("wiki-lint-status")).toHaveText(
    "No lint findings.",
  );
});

test("Wiki browse shows loading, empty, error, and cleared filter states", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockLint(page);

  const initialGate: Gate = { release: null };
  let listCalls = 0;

  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    listCalls += 1;
    const url = new URL(route.request().url());
    if (listCalls === 1) {
      await new Promise<void>((resolve) => {
        initialGate.release = resolve;
      });
      await route.fulfill({ json: { query: "", items: [] } });
      return;
    }
    if (url.searchParams.get("course") === "ada") {
      await route.fulfill({
        status: 500,
        json: {
          error: { code: "http.error", message: "Browse unavailable." },
        },
      });
      return;
    }
    await route.fulfill({
      json: { query: "", items: [conceptPage, draftPage] },
    });
  });

  await page.goto("/wiki");
  await expect(page.getByTestId("wiki-search-loading")).toBeVisible();
  await expect(page.getByTestId("wiki-search-browse")).toBeVisible();
  await releaseGate(initialGate);

  await expect(page.getByTestId("wiki-search-browse-empty")).toBeVisible();
  await expect(page.getByTestId("wiki-search-browse-empty-clear")).toHaveCount(0);

  await page.getByTestId("wiki-search-course").selectOption("ada");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBe("ada");
  await expect(page.getByTestId("wiki-search-error")).toContainText(
    "The request failed.",
  );
  await expect(page.getByTestId("wiki-search-browse-empty")).toHaveCount(0);

  await page.getByTestId("wiki-search-clear-filters").click();
  await expect
    .poll(() => new URL(page.url()).searchParams.get("course"))
    .toBeNull();
  await expect(
    page.getByTestId(`wiki-result-${conceptPage.id}`),
  ).toBeVisible();
  await expect(page.getByTestId(`wiki-result-${draftPage.id}`)).toBeVisible();
});

test("Wiki creation dialogs expose required fields, inline errors, and restore focus", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockLint(page);
  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({ json: { query: "", items: [] } });
  });

  await page.goto("/wiki");
  const newNote = page.getByTestId("wiki-new-note-button");
  await newNote.click();
  const createDialog = page.getByRole("dialog", { name: "New note" });
  await expect(createDialog).toBeVisible();

  const title = page.getByTestId("wiki-title");
  await expect(title).toBeFocused();
  await expect(title).toHaveAttribute("required", "");

  await page.getByTestId("wiki-create-submit").click();
  const createError = page.getByTestId("wiki-create-error");
  await expect(createError).toContainText("A title is required.");
  await expect(title).toHaveAttribute("aria-invalid", "true");
  await expect(title).toHaveAttribute("aria-describedby", "wiki-create-error");
  await expect(title).toBeFocused();

  await page.getByTestId("wiki-create-course").selectOption("euler");
  await expect(createError).toHaveCount(0);
  await expect(title).not.toHaveAttribute("aria-invalid", "true");

  await page.getByTestId("wiki-create-cancel").click();
  await expect(createDialog).toHaveCount(0);
  await expect(newNote).toBeFocused();

  const draftButton = page.getByTestId("wiki-draft-concept-button");
  await draftButton.click();
  const draftDialog = page.getByRole("dialog", {
    name: "Draft a concept with AI",
  });
  await expect(draftDialog).toBeVisible();

  const topic = page.getByTestId("wiki-draft-topic");
  await expect(topic).toBeFocused();
  await expect(topic).toHaveAttribute("required", "");

  await page.getByTestId("wiki-draft-submit").click();
  const draftError = page.getByTestId("wiki-draft-error");
  await expect(draftError).toContainText("Enter a topic before drafting.");
  await expect(topic).toHaveAttribute("aria-invalid", "true");
  await expect(topic).toHaveAttribute("aria-describedby", "wiki-draft-error");
  await expect(topic).toBeFocused();

  await page.getByTestId("wiki-draft-language").selectOption("fr");
  await expect(draftError).toHaveCount(0);
  await expect(topic).not.toHaveAttribute("aria-invalid", "true");

  await page.keyboard.press("Escape");
  await expect(draftDialog).toHaveCount(0);
  await expect(draftButton).toBeFocused();
});

test("Wiki home and lint panel stay contained with French copy on mobile and desktop", async ({
  page,
}) => {
  const longToken =
    "tres-long-identifiant-de-page-sans-espace-pour-verifier-le-retour-a-la-ligne".repeat(
      2,
    );
  const longLint = {
    findings: [
      {
        code: "wiki.lint.broken_link",
        severity: "error",
        page_id: `ada.note.${longToken}`,
        path: `ada/notes/${longToken}.md`,
        message: `Un message de diagnostic très long avec un jeton ${longToken}.`,
        details: {},
      },
      {
        code: "wiki.lint.orphan",
        severity: "warning",
        page_id: null,
        path: `ada/concepts/${longToken}.md`,
        message: "Cette page n'a aucun lien entrant.",
        details: {},
      },
    ],
    counts: { error: 1, warning: 1 },
    checked_at: timestamp,
  };
  const longPage = {
    ...conceptPage,
    id: `ada.note.${longToken}`,
    title: `Titre de page très long ${longToken}`,
    path: `ada/notes/${longToken}.md`,
    snippet: `Extrait de page très long ${longToken}`,
  };

  await signIn(page);
  await useFrench(page);
  await mockLint(page, longLint);
  await page.route(/\/api\/wiki\/pages(\?.*)?$/, async (route) => {
    await route.fulfill({ json: { query: "", items: [longPage] } });
  });

  await page.goto("/wiki");
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("wiki-search")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Vérification du wiki", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByTestId(`wiki-result-${longPage.id}`),
  ).toBeVisible();

  const toggle = page.getByTestId("wiki-lint-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(toggle).not.toHaveAttribute("aria-controls", "wiki-lint-details");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toHaveAttribute("aria-controls", "wiki-lint-details");
  await expect(page.getByTestId("wiki-lint-details")).toBeVisible();

  for (const viewport of [
    { name: "mobile", width: 390, height: 844 },
    { name: "desktop", width: 1280, height: 900 },
  ]) {
    await page.setViewportSize({
      width: viewport.width,
      height: viewport.height,
    });
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(
      metrics.scrollWidth,
      `${viewport.name}: page scrollWidth`,
    ).toBeLessThanOrEqual(metrics.clientWidth);

    for (const testId of [
      "wiki-search-panel",
      "wiki-lint",
      `wiki-result-${longPage.id}`,
      "wiki-lint-findings",
      "wiki-lint-finding-0",
      "wiki-lint-finding-1",
      "wiki-new-note-button",
      "wiki-draft-concept-button",
      "wiki-lint-run",
      "wiki-lint-toggle",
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
      expect(report.left, `${viewport.name}: ${testId} left`).toBeGreaterThanOrEqual(
        -1,
      );
      expect(report.right, `${viewport.name}: ${testId} right`).toBeLessThanOrEqual(
        report.viewportWidth + 1,
      );
      expect(
        report.scrollWidth,
        `${viewport.name}: ${testId} content width`,
      ).toBeLessThanOrEqual(report.clientWidth + 1);
    }
  }
});
