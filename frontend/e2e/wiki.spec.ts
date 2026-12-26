import { expect, test, type Page } from "@playwright/test";

const timestamp = "2026-12-24T10:00:00Z";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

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

async function createNote(page: Page, title: string, body: string) {
  await page.goto("/wiki");
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await page.getByTestId("wiki-new-note-button").click();
  await page.getByTestId("wiki-title").fill(title);
  await page.getByTestId("wiki-body").fill(body);
  await page.getByTestId("wiki-create-submit").click();
}

function wikiDetail(id: string, type: string) {
  return {
    id,
    course: "ada",
    type,
    title: `${type} page`,
    origin: type === "source" ? "official" : "student",
    ai_generated: false,
    status: type === "source" ? "approved" : "draft",
    path: `ada/${type}s/test.md`,
    snippet: "",
    score: 0,
    body: "# Body\n\nContent.",
    editable: type !== "source",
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
  };
}

test("creates, edits, approves, and searches a Git-backed wiki note", async ({
  page,
}) => {
  const suffix = Date.now().toString(36);
  const title = `E2E recursion ${suffix}`;
  const slug = `e2e-recursion-${suffix}`;
  const pageId = `ada.note.${slug}`;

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

  await page.getByRole("link", { name: "Wiki" }).click();
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("wiki-create")).toHaveCount(0);
  await page.getByTestId("wiki-new-note-button").click();
  const createDialog = page.getByRole("dialog", { name: "New note" });
  await expect(createDialog).toBeVisible();

  await page.getByTestId("wiki-title").fill(title);
  await page
    .getByTestId("wiki-body")
    .fill("# Definition\n\nA **recursive** function calls itself.");
  await page.getByLabel("Tags (comma separated)").fill("python, e2e");
  await page.getByTestId("wiki-create-submit").click();

  await expect(page).toHaveURL(new RegExp(`/wiki/${pageId}$`));
  await expect(page.getByTestId("wiki-page-title")).toHaveText(title);
  await expect(page.getByTestId("wiki-status")).toHaveText("Draft");
  await expect(page.getByTestId("wiki-origin")).toHaveText("Notes");
  await expect(page.locator(".wiki-markdown strong")).toHaveText("recursive");
  await expect(page.getByTestId("wiki-history").getByRole("listitem")).toHaveCount(
    1,
  );

  await page.getByTestId("wiki-edit").click();
  await page
    .getByTestId("wiki-body-input")
    .fill(
      `# Revised\n\nA recursive function calls itself until a base case.\n\nSee [[${pageId}]] and [relative](${slug}.md).`,
    );
  await page.getByTestId("wiki-save").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "committed to Git",
  );
  await expect(page.locator(".wiki-markdown")).toContainText("base case");
  await expect(
    page.locator(".wiki-markdown").getByRole("link", { name: pageId }),
  ).toHaveAttribute("href", `/wiki/${pageId}`);
  await expect(
    page.locator(".wiki-markdown").getByRole("link", { name: "relative" }),
  ).toHaveAttribute("href", `/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-history").getByRole("listitem")).toHaveCount(
    2,
  );
  await expect(
    page.getByTestId("wiki-history").getByRole("button", { name: "Revert" }),
  ).toHaveCount(2);

  await page.getByTestId("wiki-approve").click();
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
  await expect(page.getByTestId("wiki-edit")).toHaveCount(0);

  await page.getByTestId("wiki-propose").click();
  await page
    .getByTestId("wiki-body-input")
    .fill("# Proposed\n\nA recursive function needs a base case to stop.");
  await page.getByTestId("wiki-proposal-submit").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Proposal submitted",
  );
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.locator(".wiki-markdown")).not.toContainText(
    "needs a base case",
  );

  await page.goto("/system/approvals");
  await expect(page.getByTestId("review-detail")).toContainText(title);
  await page.getByTestId("review-reason").fill("Proposal reviewed in e2e.");
  await page.getByTestId("review-approve").click();
  await expect(page.getByTestId("review-notice")).toContainText("Approved");

  await page.goto(`/wiki/${pageId}`);
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.locator(".wiki-markdown")).toContainText(
    "needs a base case",
  );

  await page.goto("/wiki");
  await page.getByTestId("wiki-search").fill(title);
  await page.getByTestId("wiki-search-submit").click();
  const result = page.getByTestId(`wiki-search-wiki-${pageId}`);
  await expect(result).toBeVisible();
  await expect(result.getByText("Approved", { exact: true })).toBeVisible();
  await expect(result.getByText("Notes", { exact: true })).toBeVisible();
  await result.getByRole("link", { name: title }).click();
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
});

test("offers deletion only on eligible page types and shows impact before confirming", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const pageDetails: Record<string, ReturnType<typeof wikiDetail>> = {};
  for (const type of ["note", "concept", "synthesis", "report", "source"]) {
    const id = `ada.${type}.eligibility`;
    pageDetails[id] = wikiDetail(id, type);
  }

  let deleteRequests = 0;
  await page.route(
    /\/api\/wiki\/pages\/[^/?]+(?:\/(?:history|evidence|delete-impact))?(?:\?.*)?$/,
    async (route) => {
      const url = new URL(route.request().url());
      const rest = url.pathname.slice("/api/wiki/pages/".length).split("/");
      const id = decodeURIComponent(rest[0]);
      const suffix = rest[1];
      const target = pageDetails[id];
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
      if (route.request().method() === "DELETE" && !suffix) {
        deleteRequests += 1;
        await route.fulfill({
          json: {
            page: { ...target, status: undefined },
            commit: "abc123",
            withdrawn_review_ids: ["review-1"],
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
      if (suffix === "delete-impact") {
        await route.fulfill({
          json: {
            page: {
              id: target.id,
              course: target.course,
              type: target.type,
              title: target.title,
              origin: target.origin,
              ai_generated: target.ai_generated,
              status: target.status,
              path: target.path,
              snippet: "",
              score: 0,
            },
            incoming_links: [
              {
                id: "ada.note.linker",
                title: "Linking page",
                path: "ada/notes/linker.md",
                course: "ada",
                type: "note",
                status: "approved",
                targets: ["ada.concept.eligibility"],
              },
            ],
            pending_reviews: [
              {
                id: "review-1",
                kind: "wiki_page",
                target_id: "ada.concept.eligibility",
                course: "ada",
                tier: "normal",
                status: "pending",
                title: "Pending proposal",
                requester: "student",
                assignee: null,
                reason: "Pending update",
                created_at: timestamp,
              },
            ],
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

  for (const type of ["note", "concept", "synthesis", "report"]) {
    const id = `ada.${type}.eligibility`;
    await page.goto(`/wiki/${id}`);
    await expect(page.getByTestId("wiki-page-title")).toHaveText(
      `${type} page`,
    );
    await expect(page.getByTestId("wiki-delete")).toBeVisible();
    await expect(page.getByTestId("wiki-source-managed")).toHaveCount(0);
  }

  await page.goto("/wiki/ada.source.eligibility");
  await expect(page.getByTestId("wiki-page-title")).toHaveText("source page");
  await expect(page.getByTestId("wiki-delete")).toHaveCount(0);
  await expect(page.getByTestId("wiki-source-managed")).toContainText(
    "follows its source",
  );

  await page.goto("/wiki/ada.concept.eligibility");
  await page.getByTestId("wiki-delete").click();
  const dialog = page.getByTestId("wiki-delete-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("wiki-delete-consequences")).toContainText(
    "Page deleted",
  );
  await expect(
    dialog.getByTestId("wiki-delete-incoming-ada.note.linker"),
  ).toContainText("Linking page");
  await expect(
    dialog.getByTestId("wiki-delete-pending-review-1"),
  ).toContainText("Pending proposal");
  await expect(
    dialog.getByTestId("wiki-delete-pending-review-1"),
  ).toContainText("Requested by student");

  await dialog.getByTestId("wiki-delete-cancel").click();
  await expect(dialog).toHaveCount(0);
  expect(deleteRequests).toBe(0);

  await page.getByTestId("wiki-delete").click();
  await expect(
    dialog.getByTestId("wiki-delete-incoming-ada.note.linker"),
  ).toBeVisible();
  await dialog.getByTestId("wiki-delete-confirm").click();
  await expect.poll(() => deleteRequests).toBe(1);
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
});

test("deletes a wiki page, renders deleted links, and records the audit", async ({
  page,
}) => {
  const suffix = Date.now().toString(36);
  const targetTitle = `Delete target ${suffix}`;
  const targetId = `ada.note.delete-target-${suffix}`;
  const linkerTitle = `Delete linker ${suffix}`;
  const linkerId = `ada.note.delete-linker-${suffix}`;

  await signIn(page);
  await useEnglish(page);

  await createNote(page, targetTitle, "# Target\n\nOriginal content.");
  await expect(page).toHaveURL(new RegExp(`/wiki/${targetId}$`));
  await page.getByTestId("wiki-approve").click();
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await page.getByTestId("wiki-propose").click();
  await page
    .getByTestId("wiki-body-input")
    .fill("# Proposed\n\nPending change.");
  await page.getByTestId("wiki-proposal-submit").click();
  await expect(page.getByTestId("wiki-notice")).toContainText(
    "Proposal submitted",
  );

  await createNote(
    page,
    linkerTitle,
    `# Linker\n\nSee [[${targetId}]] and [external](https://example.com/guide.md).`,
  );
  await expect(page).toHaveURL(new RegExp(`/wiki/${linkerId}$`));
  await expect(
    page.locator(".wiki-markdown").getByRole("link", { name: targetId }),
  ).toHaveAttribute("href", `/wiki/${targetId}`);

  await page.goto(`/wiki/${targetId}`);
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await page.getByTestId("wiki-delete").click();
  const dialog = page.getByTestId("wiki-delete-dialog");
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId("wiki-delete")).toBeFocused();
  await page.getByTestId("wiki-delete").click();
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Git history is the only way");
  await expect(
    dialog.getByTestId(`wiki-delete-incoming-${linkerId}`),
  ).toContainText(linkerTitle);
  await expect(dialog.getByTestId("wiki-delete-pending-reviews")).toContainText(
    targetTitle,
  );
  await dialog.getByTestId("wiki-delete-confirm").click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
  await expect(
    page.getByRole("heading", { name: "Wiki", exact: true }),
  ).toBeVisible();

  await page.goto(`/wiki/${linkerId}`);
  await expect(page.getByTestId("wiki-deleted-link")).toHaveText(
    "Page deleted",
  );
  await expect(
    page.locator(".wiki-markdown").getByRole("link", { name: targetId }),
  ).toHaveCount(0);
  await expect(
    page.locator(".wiki-markdown").getByRole("link", { name: "external" }),
  ).toHaveAttribute("href", "https://example.com/guide.md");

  await page.goto("/system");
  await expect(page.getByText("Recent audit events")).toBeVisible();
  await expect(page.getByText("Wiki page deleted", { exact: true })).toBeVisible();
  await expect(
    page.getByText("wiki.page.delete", { exact: true }),
  ).toBeVisible();
  const auditEntry = page
    .locator('[data-testid^="system-audit-entry-"]')
    .filter({ hasText: targetId });
  await expect(auditEntry).toContainText(targetTitle);
  await expect(auditEntry).toContainText("Path");
  await expect(auditEntry).toContainText(
    `ada/notes/${targetId.slice("ada.note.".length)}.md`,
  );
  await expect(auditEntry).toContainText("Course");
  await expect(auditEntry).toContainText("Python Programming & Data Structures");
  await expect(auditEntry).toContainText("Page type");
  await expect(auditEntry).toContainText("Note");
  await expect(auditEntry).toContainText("Previous status");
  await expect(auditEntry).toContainText("Approved");
  await expect(auditEntry).toContainText("Commit");
  await expect(auditEntry).toContainText("Incoming links");
  await expect(auditEntry).toContainText(linkerTitle);
  await expect(auditEntry).toContainText("Withdrawn reviews");

  await page.goto("/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();
  await page.getByTestId("review-filter-status").selectOption("withdrawn");
  await expect(page.getByTestId("review-items")).toContainText(targetTitle);
  await expect(page.getByTestId("review-items")).toContainText("Withdrawn");
});
