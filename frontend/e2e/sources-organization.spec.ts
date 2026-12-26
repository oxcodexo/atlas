import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-17T10:00:00Z";

const baseSource = {
  media_type: "application/pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  version: 1,
  page_count: 2,
  created_at: timestamp,
  updated_at: timestamp,
  trashed_at: null,
  job: null,
};

const adaSlides = {
  ...baseSource,
  id: "org-ada-slides",
  document_id: "org-ada-slides-doc",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données",
  filename: "ada_cours.pdf",
  format: "pdf",
  status: "ready",
};

const adaNotes = {
  ...baseSource,
  id: "org-ada-notes",
  document_id: "org-ada-notes-doc",
  course: "ada",
  kind: "notes",
  sensitivity: "personal",
  title: "Notes privées",
  filename: "ada_notes.png",
  media_type: "image/png",
  format: "image",
  sha256: "b".repeat(64),
  status: "processing",
};

const eulerTd = {
  ...baseSource,
  id: "org-euler-td",
  document_id: "org-euler-td-doc",
  course: "euler",
  kind: "td",
  sensitivity: "restricted",
  title: "TD algèbre",
  filename: "euler_td.docx",
  media_type:
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  format: "docx",
  sha256: "c".repeat(64),
  status: "failed",
};

const turingExam = {
  ...baseSource,
  id: "org-turing-exam",
  document_id: "org-turing-exam-doc",
  course: "turing",
  kind: "exam",
  sensitivity: "course",
  title: "Examen ML",
  filename: "turing_exam.pptx",
  media_type:
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  format: "pptx",
  sha256: "d".repeat(64),
  status: "queued",
};

const trashedShannon = {
  ...baseSource,
  id: "org-trashed",
  document_id: "org-trashed-doc",
  course: "shannon",
  kind: "exam",
  sensitivity: "course",
  title: "Ancien examen",
  filename: "archive.pdf",
  format: "pdf",
  sha256: "e".repeat(64),
  version: 2,
  status: "ready",
  trashed_at: "2026-12-18T10:00:00Z",
};

const lifecycleSource = {
  ...baseSource,
  id: "lifecycle-source",
  document_id: "lifecycle-document",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Document de cycle de vie",
  filename: "lifecycle.pdf",
  format: "pdf",
  sha256: "f".repeat(64),
  version: 2,
  status: "ready",
};

const purgeCandidate = {
  ...baseSource,
  id: "purge-source",
  document_id: "purge-document",
  course: "turing",
  kind: "exam",
  sensitivity: "course",
  title: "Purge candidate",
  filename: "purge.pdf",
  format: "pdf",
  sha256: "1".repeat(64),
  version: 3,
  page_count: 4,
  status: "ready",
  trashed_at: "2026-12-21T09:00:00Z",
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

async function mockSources(page: Page) {
  const active = [adaSlides, adaNotes, eulerTd, turingExam];
  const trash = [trashedShannon];
  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    const view = url.searchParams.get("view");
    await route.fulfill({
      json: {
        items: view === "trash" ? trash : active,
      },
    });
  });
  await page.route(/\/api\/sources\/batches(?:\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { items: [] } });
      return;
    }
    await route.continue();
  });
}

test("Sources group by tutor, persist collapse state, filter from the URL, and reproduce copied links", async ({
  page,
  context,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockSources(page);

  await page.goto("/sources");
  await expect(page.getByRole("tabpanel")).toHaveAccessibleName("Active");
  await expect(page.getByTestId("sources-tab-active")).toHaveAttribute(
    "aria-controls",
    "sources-panel-active",
  );
  await expect(
    page.getByRole("heading", { level: 3, name: /ADA/ }),
  ).toBeVisible();
  const sections = page.locator('[data-testid^="sources-tutor-section-"]');
  await expect(sections).toHaveCount(3);
  expect(
    await sections.evaluateAll((elements) =>
      elements.map((element) => element.getAttribute("data-testid")),
    ),
  ).toEqual([
    "sources-tutor-section-ada",
    "sources-tutor-section-euler",
    "sources-tutor-section-turing",
  ]);
  await expect(page.getByTestId("sources-tutor-count-ada")).toHaveText(
    "2 sources",
  );
  await expect(page.getByTestId("sources-tutor-count-euler")).toHaveText(
    "1 source",
  );
  await expect(page.getByTestId("sources-tutor-count-turing")).toHaveText(
    "1 source",
  );
  await expect(
    page.getByTestId("sources-tutor-section-codd"),
  ).toHaveCount(0);
  await expect(
    page.getByTestId("sources-tutor-section-shannon"),
  ).toHaveCount(0);

  const adaToggle = page.getByTestId("sources-tutor-toggle-ada");
  await expect(adaToggle).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();
  await adaToggle.click();
  await expect(adaToggle).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByTestId("source-org-ada-slides")).toHaveCount(0);
  await expect(page.getByTestId("sources-tutor-count-ada")).toHaveText(
    "2 sources",
  );
  await expect(page.getByTestId("source-org-euler-td")).toBeVisible();

  await page.reload();
  await expect(
    page.getByTestId("sources-tutor-toggle-ada"),
  ).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByTestId("source-org-ada-slides")).toHaveCount(0);
  await page.getByTestId("sources-tutor-toggle-ada").click();
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();

  await page.getByTestId("sources-tutor-filter").selectOption("codd");
  await expect(page).toHaveURL(/tutor=codd/);
  await expect(sections).toHaveCount(1);
  await expect(page.getByTestId("sources-tutor-section-codd")).toBeVisible();
  await expect(page.getByTestId("sources-tutor-count-codd")).toHaveText(
    "0 sources",
  );
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("sources-tutor-filter")).toHaveValue("codd");
  await expect(page.getByTestId("sources-tutor-section-codd")).toBeVisible();
  await page.getByTestId("sources-clear-filters").click();
  await expect(sections).toHaveCount(3);

  const search = page.getByTestId("sources-search");
  await search.fill("euler_td");
  await expect(page).toHaveURL(/q=euler_td/);
  await expect(page.getByTestId("source-org-euler-td")).toBeVisible();
  await expect(page.getByTestId("source-org-ada-slides")).toHaveCount(0);
  await search.fill("notes privées");
  await expect(page.getByTestId("source-org-ada-notes")).toBeVisible();
  await expect(page.getByTestId("source-org-ada-slides")).toHaveCount(0);
  await search.fill("slides");
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await search.fill("ada cours");
  await expect(page.getByTestId("sources-empty-filtered")).toBeVisible();
  await search.fill("ada_cours");
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();

  await page.getByTestId("sources-clear-filters").click();
  await search.fill("ada");
  await page.getByTestId("sources-tutor-filter").selectOption("ada");
  await page.getByTestId("sources-kind-filter").selectOption("slides");
  await page.getByTestId("sources-format-filter").selectOption("pdf");
  await page.getByTestId("sources-status-filter").selectOption("ready");
  await page.getByTestId("sources-sensitivity-filter").selectOption("course");
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();
  await expect(page.getByTestId("source-org-ada-notes")).toHaveCount(0);
  const params = new URL(page.url()).searchParams;
  expect(params.get("q")).toBe("ada");
  expect(params.get("tutor")).toBe("ada");
  expect(params.get("kind")).toBe("slides");
  expect(params.get("format")).toBe("pdf");
  expect(params.get("status")).toBe("ready");
  expect(params.get("sensitivity")).toBe("course");

  const copied = await context.newPage();
  await mockSources(copied);
  await copied.goto(page.url());
  await expect(copied.getByTestId("sources-search")).toHaveValue("ada");
  await expect(copied.getByTestId("sources-tutor-filter")).toHaveValue("ada");
  await expect(copied.getByTestId("sources-kind-filter")).toHaveValue(
    "slides",
  );
  await expect(copied.getByTestId("sources-format-filter")).toHaveValue("pdf");
  await expect(copied.getByTestId("sources-status-filter")).toHaveValue(
    "ready",
  );
  await expect(copied.getByTestId("sources-sensitivity-filter")).toHaveValue(
    "course",
  );
  await expect(copied.getByTestId("source-org-ada-slides")).toBeVisible();
  await expect(copied.getByTestId("source-org-ada-notes")).toHaveCount(0);
  await copied.close();

  await page.getByTestId("sources-clear-filters").click();
  expect(new URL(page.url()).search).toBe("");
  await page.getByTestId("sources-tab-trash").click();
  await expect(page).toHaveURL(/tab=trash/);
  await expect(page.getByRole("tabpanel")).toHaveAccessibleName("Trash");
  await expect(page.getByTestId("sources-tab-trash")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const trashedCard = page.getByTestId("source-org-trashed");
  await expect(trashedCard).toBeVisible();
  await expect(page.getByTestId("source-trashed-org-trashed")).toHaveText(
    "In Trash",
  );
  await expect(trashedCard).toContainText("Ancien examen");
  await expect(trashedCard).toContainText("v2");
  await expect(trashedCard).toContainText("Ready");
  await expect(trashedCard).toContainText("archive.pdf");
  await expect(
    page.getByRole("heading", { name: "Trashed documents" }),
  ).toBeVisible();
  await expect(page.getByTestId("source-org-ada-slides")).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId("source-org-trashed")).toBeVisible();
  await expect(page.getByTestId("sources-tab-trash")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.getByTestId("sources-tab-active").click();
  await expect(page).not.toHaveURL(/tab=trash/);
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();
  await expect(page.getByTestId("source-org-trashed")).toHaveCount(0);
  await page.getByTestId("sources-tab-active").focus();
  await page.keyboard.press("ArrowRight");
  await expect(page).toHaveURL(/tab=trash/);
  await expect(page.getByTestId("sources-tab-trash")).toBeFocused();
  await expect(page.getByTestId("sources-tab-trash")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByTestId("source-org-trashed")).toBeVisible();
  await page.keyboard.press("ArrowLeft");
  await expect(page).not.toHaveURL(/tab=trash/);
  await expect(page.getByTestId("sources-tab-active")).toBeFocused();
  await expect(page.getByTestId("sources-tab-active")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByTestId("source-org-ada-slides")).toBeVisible();
});

test("a source moves to Trash from its card or viewer, appears in Trash, and restores", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let trashed = false;
  const trashTimestamp = "2026-12-20T12:00:00Z";
  const currentSource = () => ({
    ...lifecycleSource,
    trashed_at: trashed ? trashTimestamp : null,
  });
  page.on("dialog", (dialog) => {
    void dialog.accept();
  });

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    const view = url.searchParams.get("view");
    const items =
      view === "trash"
        ? trashed
          ? [currentSource()]
          : []
        : trashed
          ? []
          : [currentSource()];
    await route.fulfill({ json: { items } });
  });
  await page.route(/\/api\/sources\/lifecycle-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: {
          ...currentSource(),
          pages: [
            {
              id: "lifecycle-page-1",
              page_number: 1,
              engine: "docling",
              markdown: "# Cycle de vie\n\nContenu lisible.",
              text: "Cycle de vie\nContenu lisible.",
              quality_score: 0.95,
              quality_status: "pass",
              language: "fr",
              width: 595,
              height: 842,
              blocks: [],
              created_at: timestamp,
              updated_at: timestamp,
            },
          ],
        },
      });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/lifecycle-source\/trash$/, async (route) => {
    if (route.request().method() === "POST") {
      trashed = true;
      await route.fulfill({ json: currentSource() });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/lifecycle-source\/restore$/, async (route) => {
    if (route.request().method() === "POST") {
      trashed = false;
      await route.fulfill({ json: currentSource() });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources");
  await expect(page.getByTestId("source-lifecycle-source")).toBeVisible();
  await page.getByTestId("source-trash-lifecycle-source").click();
  await expect(page.getByTestId("sources-empty")).toBeVisible();
  await expect(page.getByTestId("source-lifecycle-source")).toHaveCount(0);

  await page.getByTestId("sources-tab-trash").click();
  await expect(page).toHaveURL(/tab=trash/);
  const trashedCard = page.getByTestId("source-lifecycle-source");
  await expect(trashedCard).toBeVisible();
  await expect(trashedCard).toContainText("Document de cycle de vie");
  await expect(trashedCard).toContainText("v2");
  await expect(trashedCard).toContainText("Ready");
  await expect(trashedCard).toContainText("In Trash");
  await expect(trashedCard).toContainText("lifecycle.pdf");
  await trashedCard.getByTestId("source-restore-lifecycle-source").click();
  await expect(page.getByTestId("sources-trash-empty")).toBeVisible();

  await page.getByTestId("sources-tab-active").click();
  await expect(page.getByTestId("source-lifecycle-source")).toBeVisible();

  await page.goto("/sources/lifecycle-source");
  await expect(page.getByRole("heading", { name: lifecycleSource.title })).toBeVisible();
  await page.getByTestId("viewer-trash").click();
  await expect(page.getByTestId("viewer-trash-state")).toBeVisible();
  await expect(page.getByTestId("viewer-trash-state")).toContainText("In Trash");
  await expect(page.getByTestId("viewer-trashed-badge")).toHaveText("In Trash");
  await expect(page.getByTestId("viewer-restore")).toBeVisible();
  await expect(page.getByTestId("viewer-trash")).toHaveCount(0);
  await expect(page.getByTestId("viewer-reingest")).toHaveCount(0);
  await expect(page.getByTestId("viewer-version-file")).toHaveCount(0);
  await expect(page.getByTestId("viewer-create-version")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Page 1" })).toBeVisible();
  await expect(page.getByTestId("viewer-extracted-text")).toContainText(
    "Contenu lisible.",
  );

  await page.getByTestId("viewer-restore").click();
  await expect(page.getByTestId("viewer-trash-state")).toHaveCount(0);
  await expect(page.getByTestId("viewer-trash")).toBeVisible();
  await expect(page.getByTestId("viewer-reingest")).toBeVisible();
  await expect(page.getByTestId("viewer-version-file")).toBeVisible();
});

test("permanent deletion shows consequences, blocks on citations, prevents double submit, and retries", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let purgeCalls = 0;
  let purged = false;
  let markBlockedStarted!: () => void;
  const blockedStarted = new Promise<void>((resolve) => {
    markBlockedStarted = resolve;
  });
  let releaseBlocked!: () => void;
  const blockedGate = new Promise<void>((resolve) => {
    releaseBlocked = resolve;
  });

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    const view = url.searchParams.get("view");
    await route.fulfill({
      json: {
        items:
          view === "trash" && !purged
            ? [purgeCandidate]
            : [],
      },
    });
  });
  await page.route(/\/api\/sources\/purge-source\/purge$/, async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    purgeCalls += 1;
    if (purgeCalls === 1) {
      markBlockedStarted();
      await blockedGate;
      await route.fulfill({
        status: 409,
        json: {
          error: {
            code: "source.purge_blocked",
            message: "This source is cited by other wiki pages.",
            details: {
              source_id: purgeCandidate.id,
              document_id: purgeCandidate.document_id,
              citing_pages: [
                {
                  id: "ada.note.dependency",
                  title: "Dependency notes",
                  path: "ada/notes/dependency.md",
                  course: "ada",
                  type: "note",
                  status: "approved",
                },
                {
                  id: "euler.concept.loops",
                  title: "Boucles",
                  path: "euler/concepts/loops.md",
                  course: "euler",
                  type: "concept",
                  status: "approved",
                },
              ],
            },
          },
        },
      });
      return;
    }
    purged = true;
    await route.fulfill({
      json: {
        source_id: purgeCandidate.id,
        document_id: purgeCandidate.document_id,
        versions_removed: 3,
        pages_removed: 4,
        chunks_removed: 8,
        embeddings_removed: 8,
        wiki_page: {
          id: "turing.source.purge-candidate",
          path: "turing/sources/purge-candidate.md",
          commit: "a".repeat(40),
          status: "deleted",
        },
        stored_files: [
          {
            sha256: purgeCandidate.sha256,
            path: `files/${purgeCandidate.sha256}.pdf`,
            shared: false,
            deleted: true,
          },
        ],
        audit_id: 42,
      },
    });
  });

  await page.goto("/sources?tab=trash");
  await expect(page.getByTestId("source-purge-source")).toBeVisible();
  await expect(
    page.getByRole("button", { name: /empty trash/i }),
  ).toHaveCount(0);

  await page.getByTestId("source-purge-purge-source").click();
  const dialog = page.getByTestId("purge-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Delete “Purge candidate” permanently?");
  const consequences = page.getByTestId("purge-dialog-consequences");
  await expect(consequences).toContainText(
    "Permanently removes all 3 versions of “Purge candidate”",
  );
  await expect(consequences).toContainText(
    "stored file for every version, including “purge.pdf”",
  );
  await expect(consequences).toContainText(
    "extracted pages for every version, including 4 pages from the latest version",
  );
  await expect(consequences).toContainText("chunks and embeddings");
  await expect(consequences).toContainText(
    "generated wiki source page and records the deletion in Git",
  );
  await expect(dialog).toContainText(
    "Permanent deletion applies only to this document",
  );

  const confirm = page.getByTestId("purge-dialog-confirm");
  await confirm.click();
  await blockedStarted;
  await expect(confirm).toBeDisabled();
  await expect(confirm).toHaveAttribute("aria-busy", "true");
  await expect(confirm).toHaveText("Deleting…");
  expect(purgeCalls).toBe(1);

  // Dispatching another click while the request is in flight must not start a
  // second purge request.
  await confirm.evaluate((element: HTMLButtonElement) => {
    element.dispatchEvent(
      new MouseEvent("click", { bubbles: true, cancelable: true }),
    );
  });
  await page.waitForTimeout(150);
  expect(purgeCalls).toBe(1);

  releaseBlocked();
  const conflict = page.getByTestId("purge-dialog-conflict");
  await expect(conflict).toBeVisible();
  await expect(conflict).toContainText("Permanent deletion blocked");
  await expect(
    page.getByTestId("purge-conflict-ada.note.dependency"),
  ).toContainText("Dependency notes");
  await expect(
    page.getByTestId("purge-conflict-ada.note.dependency"),
  ).toContainText("ada.note.dependency · ada/notes/dependency.md");
  await expect(
    page.getByTestId("purge-conflict-euler.concept.loops"),
  ).toContainText("Boucles");
  await expect(page.getByTestId("purge-dialog-error")).toHaveCount(0);
  await expect(confirm).toBeEnabled();
  await expect(confirm).toHaveText("Retry permanent deletion");

  await confirm.click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId("sources-trash-empty")).toBeVisible();
  expect(purgeCalls).toBe(2);
});

test("Add sources dialog stages drag-and-dropped mixed files and fills mobile screens", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await mockSources(page);
  await page.route(/\/api\/sources(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );

  await page.goto("/sources");
  await expect(page.getByTestId("sources-empty")).toBeVisible();
  await page.getByTestId("add-sources-button").click();
  const dialog = page.getByTestId("add-sources-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Add sources");
  await expect(page.getByTestId("batch-files-input")).toHaveAttribute(
    "accept",
    /\.md/,
  );

  await page.getByTestId("batch-dropzone").evaluate((element) => {
    const dataTransfer = new DataTransfer();
    dataTransfer.items.add(
      new File(["pdf bytes"], "drag_exam_2026.pdf", {
        type: "application/pdf",
      }),
    );
    dataTransfer.items.add(
      new File(["png bytes"], "notes_perso.png", { type: "image/png" }),
    );
    dataTransfer.items.add(
      new File(["# Notes de cours"], "math_notes.md", {
        type: "text/markdown",
      }),
    );
    for (const type of ["dragenter", "dragover", "drop"]) {
      element.dispatchEvent(
        new DragEvent(type, {
          bubbles: true,
          cancelable: true,
          dataTransfer,
        }),
      );
    }
  });

  await expect(page.getByTestId("batch-staged-row-0")).toContainText(
    "drag_exam_2026.pdf",
  );
  await expect(page.getByTestId("batch-title-0")).toHaveValue(
    "Drag exam 2026",
  );
  await expect(page.getByTestId("batch-kind-0")).toHaveValue("exam");
  await expect(page.getByTestId("batch-title-1")).toHaveValue("Notes perso");
  await expect(page.getByTestId("batch-kind-1")).toHaveValue("notes");
  await expect(page.getByTestId("batch-staged-row-2")).toContainText(
    "math_notes.md",
  );
  await expect(page.getByTestId("batch-title-2")).toHaveValue("Math notes");
  await expect(page.getByTestId("batch-kind-2")).toHaveValue("notes");

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId("add-sources-button")).toBeFocused();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByTestId("add-sources-button").click();
  await expect(dialog).toBeVisible();
  const box = await dialog.boundingBox();
  expect(box).not.toBeNull();
  expect(box?.width).toBeGreaterThanOrEqual(385);
  expect(box?.height).toBeGreaterThanOrEqual(820);
  await page.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId("add-sources-button")).toBeFocused();
});

test("Sources cards and dialogs keep long content and keyboard focus contained on mobile", async ({
  page,
}) => {
  const longTitle =
    "Introduction aux structures de données et aux algorithmes avancés pour la révision finale";
  const longFilename =
    "introduction_to_algorithms_and_data_structures_lecture_notes_week_12_final_review_copy.pdf";
  const longSource = {
    ...baseSource,
    id: "long-source",
    document_id: "long-source-document",
    course: "ada",
    kind: "slides",
    sensitivity: "course",
    title: longTitle,
    filename: longFilename,
    format: "pdf",
    sha256: "9".repeat(64),
    status: "ready",
  };
  const longTrashed = {
    ...longSource,
    id: "long-trashed-source",
    document_id: "long-trashed-document",
    course: "turing",
    kind: "exam",
    title: "Ancien examen très long avec un titre qui doit se replier proprement",
    sensitivity: "restricted",
    trashed_at: "2026-12-20T10:00:00Z",
    version: 2,
  };
  const longCitingPage = {
    id: `ada.note.${"dependance-tres-longue-".repeat(4)}`,
    title:
      "Notes de dépendance avec un titre suffisamment long pour tester le retour à la ligne",
    path: `ada/notes/${"segment-de-chemin-tres-long-".repeat(4)}.md`,
    course: "ada",
    type: "note",
    status: "approved",
  };

  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);
  await useEnglish(page);

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const view = new URL(route.request().url()).searchParams.get("view");
    await route.fulfill({
      json: { items: view === "trash" ? [longTrashed] : [longSource] },
    });
  });
  await page.route(/\/api\/sources\/batches(?:\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { items: [] } });
      return;
    }
    await route.continue();
  });
  await page.route(
    /\/api\/sources\/long-trashed-source\/purge$/,
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      await route.fulfill({
        status: 409,
        json: {
          error: {
            code: "source.purge_blocked",
            message: "This source is cited by other wiki pages.",
            details: {
              source_id: longTrashed.id,
              document_id: longTrashed.document_id,
              citing_pages: [longCitingPage],
            },
          },
        },
      });
    },
  );

  async function expectContained(testId: string, viewportWidth: number) {
    const report = await page.evaluate((id) => {
      const element = document.querySelector(
        `[data-testid="${id}"]`,
      ) as HTMLElement | null;
      const box = element?.getBoundingClientRect();
      return {
        documentOverflow:
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
        elementOverflow: element
          ? element.scrollWidth - element.clientWidth
          : null,
        box: box
          ? { left: box.left, right: box.right, width: box.width }
          : null,
      };
    }, testId);
    expect(report.documentOverflow, `${testId} page overflow`).toBeLessThanOrEqual(
      1,
    );
    expect(report.elementOverflow, `${testId} element overflow`).not.toBeNull();
    expect(
      report.elementOverflow!,
      `${testId} element overflow`,
    ).toBeLessThanOrEqual(1);
    expect(report.box, `${testId} box`).not.toBeNull();
    expect(report.box!.left, `${testId} left edge`).toBeGreaterThanOrEqual(-1);
    expect(
      report.box!.right,
      `${testId} right edge`,
    ).toBeLessThanOrEqual(viewportWidth + 1);
  }

  await page.goto("/sources");
  const card = page.getByTestId("source-long-source");
  await expect(card).toBeVisible();
  await expect(card).toContainText(longFilename);
  const filenameBox = await card.locator("code").first().boundingBox();
  const cardBox = await card.boundingBox();
  expect(filenameBox).not.toBeNull();
  expect(cardBox).not.toBeNull();
  expect(filenameBox!.x).toBeGreaterThanOrEqual(cardBox!.x - 1);
  expect(filenameBox!.x + filenameBox!.width).toBeLessThanOrEqual(
    cardBox!.x + cardBox!.width + 1,
  );
  await expectContained("source-long-source", 390);

  const edit = page.getByTestId("source-edit-long-source");
  await edit.click();
  const metadataDialog = page.getByTestId("edit-metadata-dialog");
  await expect(metadataDialog).toBeVisible();
  await expect(
    page.getByRole("dialog", { name: "Edit source metadata" }),
  ).toBeVisible();
  await expect(page.getByTestId("metadata-title")).toBeFocused();
  await expectContained("edit-metadata-dialog", 390);
  await page.getByTestId("metadata-sensitivity").selectOption("restricted");
  const warning = page.getByTestId("metadata-sensitivity-warning");
  await expect(warning).toBeVisible();
  const warningOverflow = await warning.evaluate(
    (element) => element.scrollWidth - element.clientWidth,
  );
  expect(warningOverflow).toBeLessThanOrEqual(1);
  await page.getByTestId("metadata-cancel").click();
  await expect(metadataDialog).toHaveCount(0);
  await expect(edit).toBeFocused();

  await page.getByTestId("sources-tab-trash").click();
  await expect(page).toHaveURL(/tab=trash/);
  const trashedCard = page.getByTestId("source-long-trashed-source");
  await expect(trashedCard).toBeVisible();
  await expectContained("source-long-trashed-source", 390);

  const purge = page.getByTestId("source-purge-long-trashed-source");
  await purge.click();
  const purgeDialog = page.getByTestId("purge-dialog");
  await expect(purgeDialog).toBeVisible();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await expectContained("purge-dialog", 390);
  await page.getByTestId("purge-dialog-confirm").click();
  const conflict = page.getByTestId("purge-dialog-conflict");
  await expect(conflict).toBeVisible();
  await expect(
    page.getByTestId(`purge-conflict-${longCitingPage.id}`),
  ).toContainText(longCitingPage.title);
  const conflictOverflow = await conflict.evaluate(
    (element) => element.scrollWidth - element.clientWidth,
  );
  expect(conflictOverflow).toBeLessThanOrEqual(1);
  await expectContained("purge-dialog", 390);
  await page.getByTestId("purge-dialog-cancel").click();
  await expect(purgeDialog).toHaveCount(0);
  await expect(purge).toBeFocused();
});
