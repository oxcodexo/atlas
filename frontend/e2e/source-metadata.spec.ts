import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-19T10:00:00Z";

const baseSource = {
  media_type: "application/pdf",
  sha256: "a".repeat(64),
  size_bytes: 2048,
  version: 1,
  page_count: 1,
  created_at: timestamp,
  updated_at: timestamp,
  trashed_at: null,
  job: null,
};

const editableSource = {
  ...baseSource,
  id: "metadata-source",
  document_id: "metadata-document",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données",
  filename: "ada_cours.pdf",
  format: "pdf",
  status: "ready",
};

const viewerSource = {
  ...baseSource,
  id: "metadata-viewer-source",
  document_id: "metadata-viewer-document",
  course: "euler",
  kind: "td",
  sensitivity: "course",
  title: "TD algèbre",
  filename: "euler_td.pdf",
  format: "pdf",
  sha256: "b".repeat(64),
  status: "ready",
};

const trashedSource = {
  ...baseSource,
  id: "metadata-trashed-source",
  document_id: "metadata-trashed-document",
  course: "turing",
  kind: "exam",
  sensitivity: "restricted",
  title: "Ancien examen",
  filename: "archive.pdf",
  format: "pdf",
  sha256: "c".repeat(64),
  status: "ready",
  trashed_at: "2026-12-20T10:00:00Z",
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
  await page.getByRole("radio", { name: "French" }).click();
  await expect(page.getByRole("heading", { name: "Paramètres" })).toBeVisible();
}

test("Edit metadata edits title and kind from a card and guards sensitivity changes", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let current = { ...editableSource };
  const patches: Record<string, unknown>[] = [];
  let nextError: { code: string; message: string } | null = null;

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    await route.fulfill({
      json: {
        items: url.searchParams.get("view") === "trash" ? [trashedSource] : [current],
      },
    });
  });
  await page.route(/\/api\/sources\/metadata-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...current, pages: [] } });
      return;
    }
    if (route.request().method() === "PATCH") {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      patches.push(body);
      if (nextError !== null) {
        const error = nextError;
        nextError = null;
        await route.fulfill({
          status: 422,
          json: { error: { ...error, details: { field: "title" } } },
        });
        return;
      }
      current = { ...current, ...body };
      delete (current as Record<string, unknown>).sensitivity_acknowledged;
      await route.fulfill({ json: current });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources");
  await page.getByTestId("source-edit-metadata-source").click();
  const dialog = page.getByTestId("edit-metadata-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Edit source metadata");
  await expect(page.getByTestId("metadata-title")).toHaveValue(
    "Structures de données",
  );
  await expect(page.getByTestId("metadata-kind")).toHaveValue("slides");
  await expect(page.getByTestId("metadata-sensitivity")).toHaveValue("course");

  // Blank titles are rejected before any request is made.
  await page.getByTestId("metadata-title").fill("   ");
  await page.getByTestId("metadata-save").click();
  await expect(page.getByTestId("metadata-dialog-error")).toHaveText(
    "The source title must be between 1 and 300 characters.",
  );
  expect(patches).toHaveLength(0);

  await page.getByTestId("metadata-title").fill("  Structures révisées  ");
  await page.getByTestId("metadata-kind").selectOption("td");
  await page.getByTestId("metadata-save").click();
  await expect(dialog).toHaveCount(0);
  expect(patches).toEqual([
    {
      title: "Structures révisées",
      course: "ada",
      kind: "td",
      sensitivity: "course",
    },
  ]);
  await expect(
    page.getByRole("link", { name: "Structures révisées" }),
  ).toBeVisible();
  await expect(page.getByTestId("source-kind-metadata-source")).toHaveText(
    "Tutorial / exercises",
  );

  // API validation errors stay visible in the dialog.
  await page.getByTestId("source-edit-metadata-source").click();
  nextError = {
    code: "source.invalid_title",
    message: "Invalid title.",
  };
  await page.getByTestId("metadata-title").fill("Server validated title");
  await page.getByTestId("metadata-save").click();
  await expect(dialog).toBeVisible();
  await expect(page.getByTestId("metadata-dialog-error")).toHaveText(
    "The source title must be between 1 and 300 characters.",
  );
  expect(patches).toHaveLength(2);

  // Sensitivity changes show the local-only warning and require an explicit
  // acknowledgement before the PATCH is sent.
  await page.getByTestId("metadata-sensitivity").selectOption("personal");
  const warning = page.getByTestId("metadata-sensitivity-warning");
  await expect(warning).toBeVisible();
  await expect(warning).toContainText("Confirm sensitivity change");
  await expect(warning).toContainText("stay local-only");
  await expect(warning).toContainText(
    "withdraws the generated wiki page and removes embeddings",
  );
  await page.getByTestId("metadata-save").click();
  await expect(page.getByTestId("metadata-dialog-error")).toHaveText(
    "Changing sensitivity requires explicit confirmation.",
  );
  expect(patches).toHaveLength(2);

  await page.getByTestId("metadata-sensitivity-confirm").check();
  await page.getByTestId("metadata-save").click();
  await expect(dialog).toHaveCount(0);
  expect(patches).toHaveLength(3);
  expect(patches[2]).toEqual({
    title: "Server validated title",
    course: "ada",
    kind: "td",
    sensitivity: "personal",
    sensitivity_acknowledged: true,
  });
  await expect(
    page.getByTestId("source-sensitivity-metadata-source"),
  ).toHaveText("Personal");
});

test("Edit metadata works from the viewer, stays read-only in Trash, and has French copy", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let current = { ...viewerSource };
  const patches: Record<string, unknown>[] = [];

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    await route.fulfill({
      json: {
        items:
          url.searchParams.get("view") === "trash"
            ? [trashedSource]
            : [current, editableSource],
      },
    });
  });
  await page.route(/\/api\/sources\/metadata-viewer-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...current, pages: [] } });
      return;
    }
    if (route.request().method() === "PATCH") {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      patches.push(body);
      current = { ...current, ...body };
      await route.fulfill({ json: current });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/metadata-trashed-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...trashedSource, pages: [] } });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources/metadata-viewer-source");
  await page.getByTestId("viewer-edit-metadata").click();
  const dialog = page.getByTestId("edit-metadata-dialog");
  await expect(dialog).toBeVisible();
  await page.getByTestId("metadata-title").fill("TD algèbre linéaire");
  await page.getByTestId("metadata-kind").selectOption("notes");
  await page.getByTestId("metadata-save").click();
  await expect(dialog).toHaveCount(0);
  expect(patches).toEqual([
    {
      title: "TD algèbre linéaire",
      course: "euler",
      kind: "notes",
      sensitivity: "course",
    },
  ]);
  await expect(
    page.getByRole("heading", { name: "TD algèbre linéaire" }),
  ).toBeVisible();
  await expect(page.getByTestId("viewer-source-kind")).toHaveText(
    "Personal notes",
  );

  await page.goto("/sources?tab=trash");
  const trashedCard = page.getByTestId("source-metadata-trashed-source");
  await expect(trashedCard).toBeVisible();
  await expect(
    page.getByTestId("source-edit-metadata-trashed-source"),
  ).toHaveCount(0);
  await page.getByRole("link", { name: "Ancien examen" }).click();
  await expect(page.getByTestId("viewer-trash-state")).toBeVisible();
  await expect(page.getByTestId("viewer-restore")).toBeVisible();
  await expect(page.getByTestId("viewer-edit-metadata")).toHaveCount(0);

  await useFrench(page);
  await page.goto("/sources");
  await page.getByTestId("source-edit-metadata-source").click();
  const frenchDialog = page.getByTestId("edit-metadata-dialog");
  await expect(frenchDialog).toBeVisible();
  await expect(frenchDialog).toContainText(
    "Modifier les métadonnées de la source",
  );
  await expect(page.getByTestId("metadata-title")).toBeVisible();
  await expect(page.getByTestId("metadata-course")).toHaveValue("ada");
  await expect(frenchDialog).toContainText(
    "Changer le cours déplace la source et sa page wiki générée vers ce tuteur",
  );
  await page.getByTestId("metadata-course").selectOption("turing");
  await expect(page.getByTestId("metadata-course-note")).toContainText(
    "Les anciens liens et URL wiki redirigent vers la page déplacée.",
  );
  await page.getByTestId("metadata-sensitivity").selectOption("restricted");
  const frenchWarning = page.getByTestId("metadata-sensitivity-warning");
  await expect(frenchWarning).toContainText(
    "Confirmer le changement de sensibilité",
  );
  await expect(frenchWarning).toContainText("restent uniquement locales");
  await expect(frenchWarning).toContainText(
    "retire la page wiki générée et supprime les embeddings",
  );
  await page.getByTestId("metadata-save").click();
  await expect(page.getByTestId("metadata-dialog-error")).toHaveText(
    "Le changement de sensibilité exige une confirmation explicite.",
  );
  expect(patches).toHaveLength(1);
  await page.getByTestId("metadata-cancel").click();
  await expect(frenchDialog).toHaveCount(0);

  await useEnglish(page);
});

test("Edit metadata moves a source to a new course and old wiki URLs and links redirect", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const oldPageId = "ada.source.structures-de-donnees";
  const newPageId = "euler.source.structures-de-donnees";
  const oldPath = "ada/sources/structures-de-donnees.md";
  const newPath = "euler/sources/structures-de-donnees.md";
  let current = { ...editableSource };
  const patches: Record<string, unknown>[] = [];

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    await route.fulfill({ json: { items: [current] } });
  });
  await page.route(/\/api\/sources\/metadata-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...current, pages: [] } });
      return;
    }
    if (route.request().method() === "PATCH") {
      const body = route.request().postDataJSON() as Record<string, unknown>;
      patches.push(body);
      current = { ...current, ...body };
      delete (current as Record<string, unknown>).sensitivity_acknowledged;
      await route.fulfill({ json: current });
      return;
    }
    await route.continue();
  });

  const commonPage = {
    course: "euler",
    type: "source",
    origin: "official",
    ai_generated: false,
    status: "approved",
    editable: false,
    links: {},
    deleted_links: [],
    sources: [],
    concepts: [],
    tags: ["source", "slides", "pdf"],
    frontmatter: {},
    reviewed_by: null,
    reviewed_at: timestamp,
    created_at: timestamp,
    updated_at: timestamp,
  };
  const movedPage = {
    ...commonPage,
    id: newPageId,
    title: "Structures de données",
    path: newPath,
    body: "# Structures de données\n\nMoved source body.",
    aliases: [oldPageId, oldPath],
  };
  const notePage = {
    ...commonPage,
    course: "ada",
    type: "note",
    origin: "student",
    editable: true,
    status: "draft",
    id: "ada.note.linker",
    title: "Linker note",
    path: "ada/notes/linker.md",
    body: `See [[${oldPageId}]] and [old relative path](../sources/structures-de-donnees.md).`,
    links: {
      [oldPageId]: newPageId,
      "../sources/structures-de-donnees.md": newPageId,
    },
  };
  const historyItems = [
    {
      commit: "a".repeat(40),
      short_commit: "aaaaaaaa",
      author: "student",
      created_at: timestamp,
      subject: `wiki: move ${newPageId} [approved] by student`,
      message: "",
      action: "move",
      status: "approved",
    },
  ];
  const evidenceBody = {
    page_id: newPageId,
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
  };

  await page.route(/\/api\/wiki\/pages\//, async (route) => {
    const pathname = new URL(route.request().url()).pathname;
    const rest = pathname.slice("/api/wiki/pages/".length);
    const segments = rest.split("/");
    const requestedId = decodeURIComponent(segments[0]);
    const suffix = segments.slice(1).join("/");
    let target: typeof movedPage | typeof notePage | undefined;
    if (requestedId === oldPageId || requestedId === newPageId) {
      target = movedPage;
    } else if (requestedId === notePage.id) {
      target = notePage;
    }
    if (!target) {
      await route.fulfill({
        status: 404,
        json: {
          error: {
            code: "wiki.page_not_found",
            message: "The requested wiki page was not found.",
            details: { page_id: requestedId },
          },
        },
      });
      return;
    }
    if (suffix === "") {
      await route.fulfill({ json: { page: target } });
      return;
    }
    if (suffix === "history") {
      await route.fulfill({ json: { items: historyItems } });
      return;
    }
    if (suffix === "evidence") {
      await route.fulfill({ json: evidenceBody });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources");
  await page.getByTestId("source-edit-metadata-source").click();
  const dialog = page.getByTestId("edit-metadata-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText(
    "Changing the course moves the source and its generated wiki page",
  );
  await expect(page.getByTestId("metadata-course")).toHaveValue("ada");
  await page.getByTestId("metadata-course").selectOption("euler");
  await expect(page.getByTestId("metadata-course-note")).toContainText(
    "Saving moves the source and its generated wiki page to the selected tutor.",
  );
  await page.getByTestId("metadata-save").click();
  await expect(dialog).toHaveCount(0);
  expect(patches).toEqual([
    {
      title: "Structures de données",
      course: "euler",
      kind: "slides",
      sensitivity: "course",
    },
  ]);
  await expect(page.getByTestId("sources-tutor-section-euler")).toContainText(
    "Structures de données",
  );
  await expect(page.getByTestId("sources-tutor-section-ada")).toHaveCount(0);

  // Opening the old URL resolves the alias and replaces it with the moved
  // canonical page URL.
  await page.goto(`/wiki/${oldPageId}`);
  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${newPageId}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Structures de données",
  );
  await expect(page.getByTestId("wiki-page")).toContainText(
    "Moved source body.",
  );

  // Links in other pages targeting the old id or old relative path resolve to
  // the moved page.
  await page.goto(`/wiki/${notePage.id}`);
  const wikiLink = page
    .locator(".wiki-markdown")
    .getByRole("link", { name: oldPageId });
  await expect(wikiLink).toHaveAttribute("href", `/wiki/${newPageId}`);
  await wikiLink.click();
  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${newPageId}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Structures de données",
  );

  await page.goto(`/wiki/${notePage.id}`);
  const relativeLink = page
    .locator(".wiki-markdown")
    .getByRole("link", { name: "old relative path" });
  await expect(relativeLink).toHaveAttribute("href", `/wiki/${newPageId}`);
  await relativeLink.click();
  await expect(page).toHaveURL(
    `http://127.0.0.1:8010/wiki/${newPageId}`,
  );
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Structures de données",
  );
});
