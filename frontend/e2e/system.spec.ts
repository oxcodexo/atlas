import { expect, test, type Locator, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { studySessionUrl } from "../src/controlUi";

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

function auditDetail(entry: Locator, label: string): Locator {
  return entry.locator(
    `xpath=.//dt[normalize-space(.)="${label}"]/following-sibling::dd[1]`,
  );
}

test("login lands on Wiki and the shell links to the stable loopback session", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const navigation = page.getByRole("navigation");
  await expect(navigation.getByRole("link")).toHaveText([
    "Sources",
    "Wiki",
    "System",
    "Settings",
  ]);
  for (const name of ["Dashboard", "Review", "Quizzes", "Progress", "Search"]) {
    await expect(
      navigation.getByRole("link", { name, exact: true }),
    ).toHaveCount(0);
  }

  const openAtlas = page.getByTestId("open-atlas");
  await expect(openAtlas).toBeVisible();
  await expect(openAtlas).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
  await expect(openAtlas).toHaveAttribute("target", "_blank");
  expect(await openAtlas.getAttribute("href")).not.toContain("token");
});

test("Open ATLAS uses configured public origin and falls back to loopback", () => {
  expect(
    studySessionUrl({ protocol: "http:", hostname: "127.0.0.1" }),
  ).toBe("http://127.0.0.1:18789/chat/atlas");
  expect(
    studySessionUrl({ protocol: "http:", hostname: "localhost" }),
  ).toBe("http://localhost:18789/chat/atlas");
  // Non-loopback browsers without configured origins fall back to the direct
  // loopback Control UI instead of guessing an HTTPS port.
  expect(
    studySessionUrl({
      protocol: "https:",
      hostname: "study.example.test",
    }),
  ).toBe("http://127.0.0.1:18789/chat/atlas");
  expect(
    studySessionUrl(
      { protocol: "https:", hostname: "study.example.test" },
      null,
      "https://ctrl.example.test/",
    ),
  ).toBe("https://ctrl.example.test/chat/atlas");
  // An explicitly configured origin still wins when the Study app is opened
  // over loopback, including a non-default loopback port.
  expect(
    studySessionUrl(
      { protocol: "http:", hostname: "127.0.0.1" },
      null,
      "https://ctrl.example.test",
    ),
  ).toBe("https://ctrl.example.test/chat/atlas");
  expect(
    studySessionUrl(
      { protocol: "http:", hostname: "localhost" },
      null,
      "http://127.0.0.1:19000",
    ),
  ).toBe("http://127.0.0.1:19000/chat/atlas");
  expect(
    studySessionUrl(
      { protocol: "https:", hostname: "study.example.test" },
      "Help me study: ADA & more",
      "https://ctrl.example.test",
    ),
  ).toBe(
    "https://ctrl.example.test/chat/atlas?draft=Help%20me%20study%3A%20ADA%20%26%20more",
  );
});

test("public Study origin renders links from the configured public Control UI origin", async ({
  browser,
}) => {
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  const dist = fileURLToPath(new URL("../dist/", import.meta.url));

  await page.route("https://study.example.test/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/config") {
      await route.fulfill({
        json: {
          public_base_url: "https://study.example.test",
          control_ui_origin: "https://ctrl.example.test",
          sandbox_origin: "https://sandbox.example.test",
        },
      });
      return;
    }
    if (url.pathname === "/api/auth/session") {
      await route.fulfill({
        json: {
          user: { id: 1, username: "student", language: "en" },
          csrf_token: "public-origin-e2e-csrf",
          expires_at: "2099-01-01T00:00:00Z",
        },
      });
      return;
    }
    if (url.pathname.startsWith("/api/")) {
      await route.fulfill({
        status: 404,
        json: { error: { code: "http.not_found", message: "Not found." } },
      });
      return;
    }
    if (url.pathname.startsWith("/assets/")) {
      await route.fulfill({ path: path.join(dist, url.pathname.slice(1)) });
      return;
    }
    await route.fulfill({ path: path.join(dist, "index.html") });
  });

  await page.goto("https://study.example.test/");
  await expect(page.getByTestId("open-atlas")).toHaveAttribute(
    "href",
    "https://ctrl.example.test/chat/atlas",
  );
  await expect(page.getByTestId("chat-moved-open-atlas")).toHaveAttribute(
    "href",
    "https://ctrl.example.test/chat/atlas",
  );

  await page.goto("https://study.example.test/system");
  await expect(page.getByTestId("system-open-atlas")).toHaveAttribute(
    "href",
    "https://ctrl.example.test/chat/atlas",
  );
  await expect(page.getByTestId("system-open-router")).toHaveCount(0);
  await context.close();
});

test("loopback browser falls back to the direct Control UI when config is unavailable", async ({
  page,
}) => {
  await page.route("**/api/config", (route) =>
    route.fulfill({
      status: 404,
      json: { error: { code: "http.not_found", message: "Not found." } },
    }),
  );
  await signIn(page);

  await expect(page.getByTestId("open-atlas")).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
});

test("anonymous old dashboard URL lands on Wiki after sign-in", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
});

test("System merges operations, links Approvals, and shows the server pending count", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/review\/pending-count$/, async (route) => {
    await route.fulfill({ json: { pending_count: 7 } });
  });

  await page.goto("/system");
  await expect(
    page.getByRole("heading", { name: "System", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("system-quick-links")).toContainText(
    "Quick links",
  );
  await expect(page.getByTestId("system-open-atlas")).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
  await expect(page.getByTestId("system-open-router")).toHaveAttribute(
    "href",
    "http://127.0.0.1:20128",
  );
  await expect(page.getByTestId("pending-approvals-badge")).toHaveText("7");
  await expect(page.getByTestId("chat-cloud-warning")).toContainText(
    "cloud-bound",
  );

  await expect(page.getByTestId("doctor-panel")).toBeVisible();
  await expect(page.getByTestId("backups-panel")).toBeVisible();
  await expect(page.getByText("Recent audit events")).toBeVisible();
  await expect(page.getByText("Model usage (30 days)")).toBeVisible();
  await expect(page.getByText("What already works")).toHaveCount(0);

  await page.getByTestId("system-approvals-link").click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();
});

test("System renders structured audit details for metadata, lifecycle, purge, and wiki deletion events", async ({
  page,
}) => {
  const timestamp = "2026-12-24T10:00:00Z";
  const auditItems = [
    {
      id: 101,
      actor: "student",
      action: "source.metadata_update",
      target_type: "source",
      target_id: "metadata-source",
      details: {
        source_id: "metadata-source",
        document_id: "metadata-document",
        versions: [
          {
            source_id: "metadata-source",
            version: 1,
            status: "ready",
            title: "Old title",
            filename: "old.pdf",
          },
        ],
        before: {
          title: "Old title",
          course: "ada",
          kind: "slides",
          sensitivity: "course",
        },
        after: {
          title: "New title",
          course: "euler",
          kind: "td",
          sensitivity: "personal",
        },
        changed_fields: ["title", "course", "kind", "sensitivity"],
      },
      created_at: timestamp,
    },
    {
      id: 102,
      actor: "student",
      action: "source.trash",
      target_type: "source",
      target_id: "lifecycle-source",
      details: {
        source_id: "lifecycle-source",
        document_id: "lifecycle-document",
        versions: [
          {
            source_id: "lifecycle-v2",
            version: 2,
            status: "ready",
            title: "Cycle de vie",
            filename: "cycle.pdf",
          },
          {
            source_id: "lifecycle-v1",
            version: 1,
            status: "superseded",
            title: "Cycle de vie",
            filename: "cycle.pdf",
          },
        ],
      },
      created_at: timestamp,
    },
    {
      id: 103,
      actor: "student",
      action: "source.restore",
      target_type: "source",
      target_id: "lifecycle-source",
      details: {
        source_id: "lifecycle-source",
        document_id: "lifecycle-document",
        versions: [
          {
            source_id: "lifecycle-v1",
            version: 1,
            status: "queued",
            title: "Cycle de vie",
            filename: "cycle.pdf",
          },
        ],
        requeued_source_ids: ["lifecycle-v1"],
      },
      created_at: timestamp,
    },
    {
      id: 104,
      actor: "student",
      action: "source.purge",
      target_type: "source",
      target_id: "purge-source",
      details: {
        source_id: "purge-source",
        document_id: "purge-document",
        versions: [
          {
            source_id: "purge-v1",
            version: 1,
            status: "ready",
            title: "Purge candidate",
            filename: "purge.pdf",
          },
        ],
        versions_removed: 3,
        pages_removed: 4,
        chunks_removed: 8,
        embeddings_removed: 8,
        stored_files: [
          {
            sha256: "a".repeat(64),
            path: "files/a.pdf",
            shared: false,
            deleted: true,
          },
          {
            sha256: "b".repeat(64),
            path: "files/b.pdf",
            shared: true,
            deleted: false,
          },
        ],
        wiki_page: {
          id: "turing.source.purge-candidate",
          path: "turing/sources/purge-candidate.md",
          commit: "a".repeat(40),
          status: "deleted",
        },
      },
      created_at: timestamp,
    },
    {
      id: 105,
      actor: "student",
      action: "wiki.page.delete",
      target_type: "wiki_page",
      target_id: "ada.note.deleted-note",
      details: {
        page_id: "ada.note.deleted-note",
        title: "Deleted note",
        course: "ada",
        type: "note",
        path: "ada/notes/deleted-note.md",
        previous_status: "approved",
        commit: "b".repeat(40),
        aliases: ["ada/notes/old-note.md"],
        incoming_links: [
          {
            id: "ada.note.linker",
            title: "Linking note",
            targets: ["ada.note.deleted-note"],
          },
        ],
        withdrawn_review_ids: ["review-1"],
      },
      created_at: timestamp,
    },
  ];

  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/system\/audit(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: auditItems } }),
  );

  await page.goto("/system");
  const entries = page.locator('[data-testid^="system-audit-entry-"]');
  await expect(entries).toHaveCount(auditItems.length);

  const metadata = entries.filter({ hasText: "New title" });
  await expect(metadata).toHaveCount(1);
  await expect(metadata).toContainText("Source metadata updated");
  await expect(metadata).toContainText("source.metadata_update");
  await expect(metadata).toContainText(
    "Changed: Title, Course, Document type, Sensitivity",
  );
  await expect(auditDetail(metadata, "Title")).toHaveText(
    "Old title → New title",
  );
  await expect(auditDetail(metadata, "Course")).toHaveText(
    "ADA — Python Programming & Data Structures → EULER — Applied Mathematics for AI",
  );
  await expect(auditDetail(metadata, "Document type")).toHaveText(
    "Slides → Tutorial / exercises",
  );
  await expect(auditDetail(metadata, "Sensitivity")).toHaveText(
    "Course → Personal",
  );

  const trash = entries.filter({ hasText: "source.trash" });
  await expect(trash).toContainText("Source moved to Trash");
  await expect(trash).toContainText("Cycle de vie");
  await expect(auditDetail(trash, "Version statuses")).toHaveText(
    "v2 Ready · v1 Superseded",
  );

  const restore = entries.filter({ hasText: "source.restore" });
  await expect(restore).toContainText("Source restored");
  await expect(auditDetail(restore, "Version statuses")).toHaveText(
    "v1 Queued",
  );
  await expect(auditDetail(restore, "Requeued versions")).toHaveText("1");

  const purge = entries.filter({ hasText: "Source deleted permanently" });
  await expect(purge).toContainText("source.purge");
  await expect(purge).toContainText("Purge candidate");
  await expect(auditDetail(purge, "Versions removed")).toHaveText("3");
  await expect(auditDetail(purge, "Pages removed")).toHaveText("4");
  await expect(auditDetail(purge, "Chunks removed")).toHaveText("8");
  await expect(auditDetail(purge, "Embeddings removed")).toHaveText("8");
  await expect(auditDetail(purge, "Stored files")).toHaveText(
    "1 of 2 deleted",
  );
  await expect(auditDetail(purge, "Wiki page")).toHaveText(
    "turing/sources/purge-candidate.md · aaaaaaaaaaaa",
  );

  const wikiDelete = entries.filter({ hasText: "Deleted note" });
  await expect(wikiDelete).toHaveCount(1);
  await expect(wikiDelete).toContainText("Wiki page deleted");
  await expect(wikiDelete).toContainText("wiki.page.delete");
  await expect(auditDetail(wikiDelete, "Path")).toHaveText(
    "ada/notes/deleted-note.md",
  );
  await expect(auditDetail(wikiDelete, "Course")).toHaveText(
    "ADA — Python Programming & Data Structures",
  );
  await expect(auditDetail(wikiDelete, "Page type")).toHaveText("Note");
  await expect(auditDetail(wikiDelete, "Previous status")).toHaveText(
    "Approved",
  );
  await expect(auditDetail(wikiDelete, "Commit")).toHaveText("bbbbbbbbbbbb");
  await expect(auditDetail(wikiDelete, "Aliases")).toHaveText(
    "ada/notes/old-note.md",
  );
  await expect(auditDetail(wikiDelete, "Incoming links")).toHaveText(
    "Linking note",
  );
  await expect(auditDetail(wikiDelete, "Withdrawn reviews")).toHaveText("1");
});

test("System shows empty backup, audit, and usage states", async ({ page }) => {
  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/system\/backups$/, (route) =>
    route.fulfill({
      json: {
        configured: false,
        latest: null,
        items: [],
        last_restore_test: null,
        last_successful_restore_test: null,
        restore_tests: [],
        retention: { daily: 7, weekly: 4, monthly: 6 },
      },
    }),
  );
  await page.route(/\/api\/system\/audit(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/system\/usage(\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        days: 30,
        summary: {
          calls: 0,
          prompt_tokens: 0,
          completion_tokens: 0,
          total_tokens: 0,
          average_latency_ms: 0,
          estimated_cost_usd: null,
        },
        items: [],
      },
    }),
  );

  await page.goto("/system");
  await expect(page.getByTestId("backups-empty")).toContainText(
    "No backup has run yet.",
  );
  await expect(page.getByTestId("system-audit-empty")).toContainText(
    "No audit events yet.",
  );
  await expect(page.getByTestId("usage-panel")).toContainText(
    "not reported by the router",
  );
  await expect(page.getByTestId("backups-loading")).toHaveCount(0);
  await expect(page.getByTestId("system-audit-loading")).toHaveCount(0);
  await expect(page.getByTestId("usage-loading")).toHaveCount(0);
});

test("System shows an error state in each operations card", async ({ page }) => {
  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/system\/backups$/, (route) =>
    route.fulfill({
      status: 500,
      json: {
        error: {
          code: "e2e.backups_unavailable",
          message: "Backups backend unavailable.",
        },
      },
    }),
  );
  await page.route(/\/api\/system\/audit(\?.*)?$/, (route) =>
    route.fulfill({
      status: 500,
      json: {
        error: {
          code: "e2e.audit_unavailable",
          message: "Audit backend unavailable.",
        },
      },
    }),
  );
  await page.route(/\/api\/system\/usage(\?.*)?$/, (route) =>
    route.fulfill({
      status: 500,
      json: {
        error: {
          code: "e2e.usage_unavailable",
          message: "Usage backend unavailable.",
        },
      },
    }),
  );

  await page.goto("/system");
  await expect(page.getByTestId("backups-panel")).toContainText(
    "Backups backend unavailable.",
  );
  await expect(page.getByTestId("system-operations-error")).toContainText(
    "Backups backend unavailable.",
  );
  await expect(page.getByTestId("usage-panel")).toContainText(
    "Usage backend unavailable.",
  );
  await expect(page.getByTestId("usage-error")).toContainText(
    "Usage backend unavailable.",
  );
  await expect(page.getByTestId("audit-panel")).toContainText(
    "Audit backend unavailable.",
  );
  await expect(page.getByTestId("system-audit-error")).toContainText(
    "Audit backend unavailable.",
  );
  await expect(page.getByTestId("backups-loading")).toHaveCount(0);
  await expect(page.getByTestId("usage-loading")).toHaveCount(0);
  await expect(page.getByTestId("system-audit-loading")).toHaveCount(0);
  await expect(page.getByTestId("backups-empty")).toHaveCount(0);
  await expect(page.getByTestId("system-audit-empty")).toHaveCount(0);
  await expect(page.getByTestId("system-quick-links")).toBeVisible();
});

test("System keeps long audit content inside the viewport on mobile and desktop", async ({
  page,
}) => {
  const longToken = "unbroken".repeat(24);
  const timestamp = "2026-12-27T07:00:00Z";
  const auditItems = [
    {
      id: 9001,
      actor: `student-${longToken}`,
      action: `custom.${longToken}`,
      target_type: "source",
      target_id: longToken,
      details: {
        title: `Title ${longToken}`,
        reason: `Reason ${longToken}`,
        changed_fields: ["title"],
      },
      created_at: timestamp,
    },
    {
      id: 9002,
      actor: "student",
      action: "source.metadata_update",
      target_type: "source",
      target_id: "long-metadata-source",
      details: {
        title: `Metadata ${longToken}`,
        changed_fields: ["title"],
        before: { title: `Old ${longToken}` },
        after: { title: `New ${longToken}` },
      },
      created_at: timestamp,
    },
  ];

  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/system\/audit(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: auditItems } }),
  );

  for (const viewport of [
    { width: 390, height: 844 },
    { width: 1280, height: 900 },
  ]) {
    await page.setViewportSize(viewport);
    await page.goto("/system");
    await expect(page.getByTestId("system-audit-entry-9001")).toBeVisible();
    await expect(page.getByTestId("system-audit-entry-9002")).toBeVisible();
    await expect(page.getByTestId("system-audit-entry-9002")).toContainText(
      "Metadata",
    );

    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);

    const overflowing = await page.evaluate(() => {
      const root = document.querySelector('[data-testid="system-page"]');
      if (!root) {
        return ["missing system page"];
      }
      return Array.from(root.querySelectorAll("*"))
        .filter((element) => {
          const style = getComputedStyle(element);
          return (
            element.clientWidth > 0 &&
            element.scrollWidth > element.clientWidth + 1 &&
            style.overflowX === "visible"
          );
        })
        .map((element) => `${element.tagName}.${element.className}`);
    });
    expect(overflowing).toEqual([]);
  }
});

test("System and Approvals render French labels without horizontal overflow", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/settings");
  await page.locator('input[name="language"][value="fr"]').click();
  await expect(
    page.getByRole("heading", { name: "Paramètres", exact: true }),
  ).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  for (const destination of [
    { path: "/system", heading: "Système" },
    { path: "/system/approvals", heading: "Approbations" },
  ]) {
    await page.goto(destination.path);
    await expect(
      page.getByRole("heading", { name: destination.heading, exact: true }),
    ).toBeVisible();
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);
  }

  await page.goto("/settings");
  await page.locator('input[name="language"][value="en"]').click();
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
});

test("legacy routes redirect or point to ATLAS chat", async ({ page }) => {
  await signIn(page);
  await useEnglish(page);

  await page.goto("/review");
  await expect(page).toHaveURL("http://127.0.0.1:8010/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();

  for (const legacy of [
    { path: "/", heading: "Dashboard" },
    { path: "/quizzes", heading: "Quizzes" },
    { path: "/quizzes/quiz-e2e-1", heading: "Quizzes" },
    { path: "/progress", heading: "Progress" },
    { path: "/progress/concepts/ada.concept.recursion", heading: "Progress" },
  ]) {
    await page.goto(legacy.path);
    await expect(page).toHaveURL(`http://127.0.0.1:8010${legacy.path}`);
    await expect(page.getByTestId("chat-moved-notice")).toContainText(
      "This lives in ATLAS chat",
    );
    await expect(
      page.getByRole("heading", { name: legacy.heading, exact: true }),
    ).toBeVisible();
    await expect(page.getByTestId("chat-moved-open-atlas")).toHaveAttribute(
      "href",
      "http://127.0.0.1:18789/chat/atlas",
    );
  }
});
