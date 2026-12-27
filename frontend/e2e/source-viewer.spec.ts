import { expect, test, type Locator, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-22T10:00:00Z";

const longUrl = `https://example.invalid/${"chemin-tres-long-".repeat(12)}`;

const viewerSource = {
  id: "viewer-audit-source",
  document_id: "viewer-audit-document",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données — notes complètes",
  filename:
    "analyse-structures-donnees-complexite-algorithmique-notes-completes-2026.pdf",
  media_type: "application/pdf",
  format: "pdf",
  sha256: "c".repeat(64),
  size_bytes: 4096,
  version: 2,
  status: "ready",
  page_count: 2,
  created_at: timestamp,
  updated_at: timestamp,
  trashed_at: null,
  job: null,
  pages: [
    {
      id: "viewer-audit-page-1",
      page_number: 1,
      engine: "docling",
      markdown: `# Liste chainée\n\nRéférence : ${longUrl}`,
      text: "Liste chainée\nUne liste chainée stocke des noeuds.",
      quality_score: 0.94,
      quality_status: "pass",
      language: "fr",
      width: 595,
      height: 842,
      blocks: [
        {
          kind: "text",
          text: "Une liste chainée stocke des noeuds.",
          markdown: "Une liste chainée stocke des noeuds.",
          bbox: [0.1, 0.1, 0.8, 0.2],
        },
        {
          kind: "table",
          text: "Tableau des complexités",
          markdown: "Tableau des complexités",
          bbox: [0.1, 0.3, 0.9, 0.5],
        },
        {
          kind: "formula",
          text: "O(n)",
          markdown: "O(n)",
          bbox: null,
        },
      ],
      created_at: timestamp,
      updated_at: timestamp,
    },
    {
      id: "viewer-audit-page-2",
      page_number: 2,
      engine: "docling",
      markdown: "# Complexité\n\nLa contrainte principale est le temps.",
      text: "Complexité\nLa contrainte principale est le temps.",
      quality_score: 0.55,
      quality_status: "failed",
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
        {
          kind: "formula",
          text: "T(n) = O(n log n)",
          markdown: "T(n) = O(n log n)",
          bbox: [0.25, 0.55, 0.7, 0.62],
        },
      ],
      created_at: timestamp,
      updated_at: timestamp,
    },
  ],
};

const matchSourceRoute = /\/api\/sources\/viewer-audit-source(\?.*)?$/;

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
}

async function useLanguage(page: Page, language: "en" | "fr") {
  await page.goto("/settings");
  const input = page.locator(
    `input[name="language"][value="${language}"]`,
  );
  if (!(await input.isChecked())) {
    await input.click();
    await expect(
      page.getByRole("heading", {
        name: language === "en" ? "Settings" : "Paramètres",
      }),
    ).toBeVisible();
  }
}

async function setTheme(page: Page, mode: "light" | "dark") {
  await page.getByTestId("theme-menu").click();
  await page.getByTestId(`theme-${mode}`).click();
  await expect(page.locator("html")).toHaveAttribute(
    "data-resolved-theme",
    mode,
  );
}

async function expectVisibleFocus(page: Page, target: Locator) {
  await target.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(target).toBeFocused();
  const style = await target.evaluate((element) => {
    const computed = getComputedStyle(element);
    return {
      boxShadow: computed.boxShadow,
      outlineStyle: computed.outlineStyle,
      outlineWidth: computed.outlineWidth,
    };
  });
  expect(
    style.boxShadow !== "none" ||
      (style.outlineStyle !== "none" && style.outlineWidth !== "0px"),
    "focused control shows a visible focus indicator",
  ).toBe(true);
}

const ACTIVE_VIEWER_IDS = [
  "viewer-copy-citation",
  "viewer-edit-metadata",
  "viewer-reingest",
  "viewer-trash",
  "viewer-version-file",
  "viewer-create-version",
  "viewer-page-1",
  "viewer-page-2",
  "viewer-page-preview",
  "viewer-extracted-text",
  "viewer-block-list",
];

async function expectViewerFits(
  page: Page,
  width: number,
  label: string,
  testIds: string[],
) {
  const overflow = await page.evaluate(() => {
    const root = document.documentElement;
    const body = document.body;
    return {
      document: root.scrollWidth - root.clientWidth,
      body: body.scrollWidth - body.clientWidth,
    };
  });
  expect(
    overflow.document,
    `${label}: document scrollWidth exceeds clientWidth`,
  ).toBeLessThanOrEqual(1);
  expect(
    overflow.body,
    `${label}: body scrollWidth exceeds clientWidth`,
  ).toBeLessThanOrEqual(1);

  for (const testId of testIds) {
    const locator = page.getByTestId(testId);
    await expect(locator, `${label}: ${testId} is visible`).toBeVisible();
    const box = await locator.boundingBox();
    expect(box, `${label}: ${testId} has a layout box`).not.toBeNull();
    if (box) {
      expect(
        box.x,
        `${label}: ${testId} starts inside the viewport`,
      ).toBeGreaterThanOrEqual(-1);
      expect(
        box.x + box.width,
        `${label}: ${testId} ends inside the viewport`,
      ).toBeLessThanOrEqual(width + 1);
    }
  }

  const extracted = page.getByTestId("viewer-extracted-text");
  const extractedOverflow = await extracted.evaluate(
    (element) => element.scrollWidth - element.clientWidth,
  );
  expect(
    extractedOverflow,
    `${label}: extracted text wraps instead of scrolling horizontally`,
  ).toBeLessThanOrEqual(1);
}

test("source viewer preserves citation navigation and exposes accessible preview controls and copy feedback", async ({
  page,
}) => {
  await page.addInitScript(() => {
    let copiedText = "";
    Object.defineProperty(window, "__viewerCopiedText", {
      configurable: true,
      get: () => copiedText,
    });
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: async (text: string) => {
          copiedText = text;
        },
      },
    });
  });

  await signIn(page);
  await useLanguage(page, "en");
  await page.route(matchSourceRoute, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: viewerSource });
      return;
    }
    await route.continue();
  });

  await page.goto(
    "/sources/viewer-audit-source?page=2&bbox=0.2,0.4,0.8,0.5",
  );
  await expect(
    page.getByRole("heading", { name: viewerSource.title, exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Page 2" })).toBeVisible();
  await expect(page.getByTestId("viewer-page-2")).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByTestId("bbox-highlight")).toBeVisible();

  const preview = page.getByTestId("viewer-page-preview");
  await expect(preview).toBeVisible();
  await expect(preview.getByRole("button")).toHaveCount(2);
  const previewText = preview.getByRole("button", {
    name: "text: La contrainte principale est le temps.",
  });
  const previewFormula = preview.getByRole("button", {
    name: "formula: T(n) = O(n log n)",
  });
  await expect(previewText).toHaveAttribute("aria-pressed", "true");
  await expect(previewFormula).toHaveAttribute("aria-pressed", "false");

  const blockList = page.getByTestId("viewer-block-list");
  const listText = blockList.getByRole("button", {
    name: /La contrainte principale est le temps\./,
  });
  const listFormula = blockList.getByRole("button", {
    name: /formula.*T\(n\) = O\(n log n\)/,
  });
  await expect(listText).toHaveAttribute("aria-pressed", "true");
  await expect(listFormula).toHaveAttribute("aria-pressed", "false");

  await previewFormula.focus();
  await page.keyboard.press("Enter");
  await expect
    .poll(() => new URL(page.url()).searchParams.get("bbox"))
    .toBe("0.25,0.55,0.7,0.62");
  await expect(page.getByTestId("bbox-highlight")).toHaveAttribute(
    "style",
    /left: 25%/,
  );
  await expect(previewFormula).toHaveAttribute("aria-pressed", "true");
  await expect(previewText).toHaveAttribute("aria-pressed", "false");
  await expect(listFormula).toHaveAttribute("aria-pressed", "true");
  await expect(listText).toHaveAttribute("aria-pressed", "false");

  const copyButton = page.getByTestId("viewer-copy-citation");
  await copyButton.click();
  await expect(copyButton).toHaveText("Link copied");
  await expect(page.getByTestId("viewer-copy-status")).toHaveText(
    "Link copied",
  );
  await expect(page.getByTestId("viewer-copy-status")).toHaveAttribute(
    "role",
    "status",
  );
  const copiedText = await page.evaluate(
    () =>
      (window as unknown as { __viewerCopiedText?: string })
        .__viewerCopiedText,
  );
  expect(copiedText).toBeTruthy();
  const copiedUrl = new URL(copiedText ?? "");
  expect(copiedUrl.origin).toBe("http://127.0.0.1:8010");
  expect(copiedUrl.pathname).toBe("/sources/viewer-audit-source");
  expect(copiedUrl.searchParams.get("page")).toBe("2");
  expect(copiedUrl.searchParams.get("bbox")).toBe("0.25,0.55,0.7,0.62");

  await page.getByTestId("viewer-page-1").click();
  await expect(page.getByRole("heading", { name: "Page 1" })).toBeVisible();
  await expect(page).toHaveURL(/\/sources\/viewer-audit-source\?page=1$/);
  await expect(page.getByTestId("viewer-page-1")).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect(page.getByTestId("bbox-highlight")).toHaveCount(0);
  await expect(copyButton).toHaveText("Copy citation link");
  await expect(page.getByTestId("viewer-copy-status")).toHaveText("");

  const unpositioned = blockList.getByRole("button", {
    name: /formula.*O\(n\)/,
  });
  await expect(unpositioned).toBeDisabled();
});

test("source viewer exposes ingestion progress and expandable technical details", async ({
  page,
}) => {
  await signIn(page);
  await useLanguage(page, "en");

  const processingSource = {
    ...viewerSource,
    id: "viewer-job-source",
    status: "processing",
    job: {
      id: "viewer-job-1",
      kind: "ingest",
      status: "failed",
      progress: 42,
      stage: "extract",
      attempts: 2,
      max_attempts: 3,
      last_error: "Model gateway timed out while parsing page 1.",
      created_at: timestamp,
      started_at: timestamp,
      finished_at: null,
    },
  };
  await page.route(
    /\/api\/sources\/viewer-job-source(\?.*)?$/,
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: processingSource });
        return;
      }
      await route.continue();
    },
  );

  await page.goto("/sources/viewer-job-source");
  await expect(
    page.getByRole("heading", { name: viewerSource.title, exact: true }),
  ).toBeVisible();

  const progress = page.getByRole("progressbar", {
    name: "Ingestion job",
  });
  await expect(progress).toBeVisible();
  await expect(progress).toHaveAttribute("aria-valuenow", "42");
  await expect(progress).toHaveAttribute("aria-valuemin", "0");
  await expect(progress).toHaveAttribute("aria-valuemax", "100");

  const errorText = "Model gateway timed out while parsing page 1.";
  await expect(page.getByText(errorText)).toBeHidden();
  const summary = page.getByText("Technical details", { exact: true });
  await expect(summary).toBeVisible();
  await summary.click();
  await expect(page.getByText(errorText)).toBeVisible();
});

test("source viewer fits desktop and mobile in both themes and languages with visible focus and no console errors", async ({
  page,
}) => {
  await signIn(page);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(message.text());
    }
  });
  await page.route(matchSourceRoute, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: viewerSource });
      return;
    }
    await route.continue();
  });

  await useLanguage(page, "en");
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/sources/viewer-audit-source?page=1");
  await expect(
    page.getByRole("heading", { name: viewerSource.title, exact: true }),
  ).toBeVisible();
  await expectViewerFits(page, 1280, "en-1280-light", ACTIVE_VIEWER_IDS);
  await expectVisibleFocus(
    page,
    page.getByTestId("viewer-copy-citation"),
  );
  await expectVisibleFocus(
    page,
    page
      .getByTestId("viewer-page-preview")
      .getByRole("button", { name: /Une liste chainée/ }),
  );

  for (const language of ["en", "fr"] as const) {
    if (language === "fr") {
      await useLanguage(page, "fr");
    }
    for (const [width, height] of [
      [1280, 900],
      [390, 844],
    ] as const) {
      await page.setViewportSize({ width, height });
      for (const mode of ["light", "dark"] as const) {
        await page.goto("/sources/viewer-audit-source?page=1");
        await expect(
          page.getByRole("heading", {
            name: viewerSource.title,
            exact: true,
          }),
        ).toBeVisible();
        if (language === "fr") {
          await expect(
            page.getByRole("heading", { name: "Texte extrait" }),
          ).toBeVisible();
          await expect(page.getByTestId("viewer-copy-citation")).toContainText(
            "Copier le lien de citation",
          );
        }
        await setTheme(page, mode);
        await expect(page.getByTestId("viewer-page-1")).toHaveAttribute(
          "aria-current",
          "page",
        );
        await expectViewerFits(
          page,
          width,
          `${language}-${width}-${mode}`,
          ACTIVE_VIEWER_IDS,
        );
      }
    }
  }

  expect(errors, "no console or page errors").toEqual([]);
});

test("trashed sources stay read-only with warning notices and fit on mobile in both languages", async ({
  page,
}) => {
  await signIn(page);
  await useLanguage(page, "en");

  const trashedSource = {
    ...viewerSource,
    id: "viewer-trashed-source",
    title: "Archive restreinte",
    filename: "archive-restreinte.pdf",
    sensitivity: "restricted",
    trashed_at: "2026-12-21T09:00:00Z",
  };
  await page.route(
    /\/api\/sources\/viewer-trashed-source(\?.*)?$/,
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: trashedSource });
        return;
      }
      await route.continue();
    },
  );

  const trashIds = [
    "viewer-copy-citation",
    "viewer-restore",
    "viewer-trashed-badge",
    "viewer-trash-state",
    "viewer-sensitivity-warning",
    "viewer-page-1",
    "viewer-page-preview",
    "viewer-extracted-text",
    "viewer-block-list",
  ];

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/sources/viewer-trashed-source");
  await expect(
    page.getByRole("heading", { name: "Archive restreinte" }),
  ).toBeVisible();
  await expect(
    page.getByTestId("viewer-trash-state").getByRole("heading", {
      name: "In Trash",
    }),
  ).toBeVisible();
  await expect(page.getByTestId("viewer-trashed-badge")).toHaveText("In Trash");
  await expect(page.getByTestId("viewer-restore")).toContainText("Restore");
  await expect(page.getByTestId("viewer-sensitivity-warning")).toContainText(
    "stays on this machine",
  );
  for (const absent of [
    "viewer-edit-metadata",
    "viewer-reingest",
    "viewer-trash",
    "viewer-version-file",
    "viewer-create-version",
  ]) {
    await expect(page.getByTestId(absent)).toHaveCount(0);
  }
  await expectViewerFits(page, 390, "trash-en-390", trashIds);

  await useLanguage(page, "fr");
  await page.goto("/sources/viewer-trashed-source");
  await expect(
    page.getByTestId("viewer-trash-state").getByRole("heading", {
      name: "Dans la corbeille",
    }),
  ).toBeVisible();
  await expect(page.getByTestId("viewer-restore")).toContainText("Restaurer");
  await expect(page.getByTestId("viewer-sensitivity-warning")).toContainText(
    "Contenu réservé à cette machine",
  );
  await expectViewerFits(page, 390, "trash-fr-390", trashIds);
});
