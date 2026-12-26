import { expect, test, type Locator, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const timestamp = "2026-12-22T10:00:00Z";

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

const activeSource = {
  ...baseSource,
  id: "actions-source",
  document_id: "actions-source-document",
  course: "ada",
  kind: "slides",
  sensitivity: "course",
  title: "Structures de données",
  filename: "actions.pdf",
  format: "pdf",
  status: "ready",
};

const trashedSource = {
  ...baseSource,
  id: "actions-trashed-source",
  document_id: "actions-trashed-document",
  course: "turing",
  kind: "exam",
  sensitivity: "restricted",
  title: "Ancien examen",
  filename: "archived.pdf",
  format: "pdf",
  sha256: "b".repeat(64),
  version: 2,
  status: "ready",
  trashed_at: "2026-12-21T09:00:00Z",
};

type ActionExpectation = {
  locator: Locator;
  name: string;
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

async function mockSourceLists(
  page: Page,
  lists: { active: () => unknown[]; trash: () => unknown[] },
) {
  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    const url = new URL(route.request().url());
    await route.fulfill({
      json: {
        items: url.searchParams.get("view") === "trash"
          ? lists.trash()
          : lists.active(),
      },
    });
  });
}

async function expectIconOnly(
  action: Locator,
  accessibleName: string,
) {
  await expect(action).toBeVisible();
  await expect(action).toHaveAccessibleName(accessibleName);
  await expect(action.locator("svg")).toHaveCount(1);
  expect((await action.innerText()).trim()).toBe("");
}

async function expectHoverTooltip(
  page: Page,
  action: Locator,
  label: string,
) {
  await action.hover();
  const tooltip = page.getByRole("tooltip");
  await expect(tooltip).toBeVisible();
  await expect(tooltip).toHaveText(label);
  // Radix creates a pointer grace area on the leave event, so a second move
  // outside the grace area is needed to dismiss the hoverable tooltip.
  await page.mouse.move(0, 0);
  await page.mouse.move(1, 1);
  await expect(tooltip).toHaveCount(0);
}

async function expectKeyboardFocusTooltips(
  page: Page,
  start: Locator,
  actions: ActionExpectation[],
) {
  await page.mouse.move(0, 0);
  await start.focus();
  for (const action of actions) {
    await page.keyboard.press("Tab");
    await expect(action.locator).toBeFocused();
    const tooltip = page.getByRole("tooltip");
    await expect(tooltip).toBeVisible();
    await expect(tooltip).toHaveText(action.name);
  }
}

test("active source card actions are icon-only with tooltips and still work", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let movedToTrash = false;
  let reingestCalls = 0;
  let releaseReingest!: () => void;
  const reingestGate = new Promise<void>((resolve) => {
    releaseReingest = resolve;
  });

  await mockSourceLists(page, {
    active: () =>
      movedToTrash ? [] : reingestCalls > 0
        ? [{ ...activeSource, status: "processing" }]
        : [activeSource],
    trash: () => (movedToTrash ? [{ ...activeSource, trashed_at: timestamp }] : []),
  });
  await page.route(/\/api\/sources\/actions-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...activeSource, pages: [] } });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/actions-source\/reingest$/, async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    reingestCalls += 1;
    await reingestGate;
    await route.fulfill({ json: { ...activeSource, status: "processing" } });
  });
  await page.route(/\/api\/sources\/actions-source\/trash$/, async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    movedToTrash = true;
    await route.fulfill({
      json: { ...activeSource, trashed_at: timestamp },
    });
  });

  await page.goto("/sources");
  const card = page.getByTestId("source-actions-source");
  const open = card.getByTestId("source-open-actions-source");
  const edit = card.getByTestId("source-edit-actions-source");
  const reingest = card.getByTestId("source-reingest-actions-source");
  const trash = card.getByTestId("source-trash-actions-source");
  const actions: ActionExpectation[] = [
    { locator: open, name: "Open" },
    { locator: edit, name: "Edit metadata" },
    { locator: reingest, name: "Reingest" },
    { locator: trash, name: "Move to Trash" },
  ];

  for (const action of actions) {
    await expectIconOnly(action.locator, action.name);
    await expectHoverTooltip(page, action.locator, action.name);
  }
  await expect(trash).toHaveClass(/text-destructive/);
  await expectKeyboardFocusTooltips(
    page,
    card.getByRole("link", { name: activeSource.title }),
    actions,
  );

  await open.click();
  await expect(page).toHaveURL(/\/sources\/actions-source$/);
  await expect(
    page.getByRole("heading", { name: activeSource.title }),
  ).toBeVisible();
  await page.goBack();
  await expect(card).toBeVisible();

  await edit.click();
  const metadataDialog = page.getByTestId("edit-metadata-dialog");
  await expect(metadataDialog).toBeVisible();
  await page.getByTestId("metadata-cancel").click();
  await expect(metadataDialog).toHaveCount(0);
  await expect(edit).toBeFocused();

  await reingest.click();
  await expect(reingest).toBeDisabled();
  await expect(reingest).toHaveAttribute("aria-busy", "true");
  expect(reingestCalls).toBe(1);
  releaseReingest();
  await expect(card).toContainText("Ingesting…");
  await expect(reingest).toBeDisabled();

  page.once("dialog", (dialog) => {
    void dialog.accept();
  });
  await trash.click();
  await expect(page.getByTestId("sources-empty")).toBeVisible();
  await expect(card).toHaveCount(0);

  await page.getByTestId("sources-tab-trash").click();
  await expect(page).toHaveURL(/tab=trash/);
  await expect(card).toBeVisible();
  await expect(card.getByTestId("source-restore-actions-source")).toHaveAccessibleName(
    "Restore",
  );
  await expect(card.getByTestId("source-purge-actions-source")).toHaveAccessibleName(
    "Delete permanently",
  );
});

test("trash card actions are icon-only with tooltips and restore or open purge", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  let trashed = true;
  let restoreCalls = 0;
  let releaseRestore!: () => void;
  const restoreGate = new Promise<void>((resolve) => {
    releaseRestore = resolve;
  });

  await mockSourceLists(page, {
    active: () => (trashed ? [] : [{ ...trashedSource, trashed_at: null }]),
    trash: () => (trashed ? [trashedSource] : []),
  });
  await page.route(
    /\/api\/sources\/actions-trashed-source\/restore$/,
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      restoreCalls += 1;
      await restoreGate;
      trashed = false;
      await route.fulfill({ json: { ...trashedSource, trashed_at: null } });
    },
  );

  await page.goto("/sources?tab=trash");
  const card = page.getByTestId("source-actions-trashed-source");
  const open = card.getByTestId("source-open-actions-trashed-source");
  const restore = card.getByTestId("source-restore-actions-trashed-source");
  const purge = card.getByTestId("source-purge-actions-trashed-source");
  const actions: ActionExpectation[] = [
    { locator: open, name: "Open" },
    { locator: restore, name: "Restore" },
    { locator: purge, name: "Delete permanently" },
  ];

  for (const action of actions) {
    await expectIconOnly(action.locator, action.name);
    await expectHoverTooltip(page, action.locator, action.name);
  }
  await expect(purge).toHaveClass(/text-destructive/);
  await expectKeyboardFocusTooltips(
    page,
    card.getByRole("link", { name: trashedSource.title }),
    actions,
  );

  await purge.click();
  const purgeDialog = page.getByTestId("purge-dialog");
  await expect(purgeDialog).toBeVisible();
  await page.getByTestId("purge-dialog-cancel").click();
  await expect(purgeDialog).toHaveCount(0);

  await restore.click();
  await expect(restore).toBeDisabled();
  expect(restoreCalls).toBe(1);
  releaseRestore();
  await expect(page.getByTestId("sources-trash-empty")).toBeVisible();
  await expect(card).toHaveCount(0);
});

test("source and trash card actions use translated accessible names and tooltips in French", async ({
  page,
}) => {
  await signIn(page);
  await useFrench(page);

  await mockSourceLists(page, {
    active: () => [activeSource],
    trash: () => [trashedSource],
  });

  await page.goto("/sources");
  const activeCard = page.getByTestId("source-actions-source");
  const activeActions: ActionExpectation[] = [
    {
      locator: activeCard.getByTestId("source-open-actions-source"),
      name: "Ouvrir",
    },
    {
      locator: activeCard.getByTestId("source-edit-actions-source"),
      name: "Modifier les métadonnées",
    },
    {
      locator: activeCard.getByTestId("source-reingest-actions-source"),
      name: "Réingérer",
    },
    {
      locator: activeCard.getByTestId("source-trash-actions-source"),
      name: "Mettre à la corbeille",
    },
  ];
  for (const action of activeActions) {
    await expectIconOnly(action.locator, action.name);
    await expectHoverTooltip(page, action.locator, action.name);
  }
  await expectKeyboardFocusTooltips(
    page,
    activeCard.getByRole("link", { name: activeSource.title }),
    activeActions,
  );

  await page.goto("/sources?tab=trash");
  const trashCard = page.getByTestId("source-actions-trashed-source");
  const trashActions: ActionExpectation[] = [
    {
      locator: trashCard.getByTestId("source-open-actions-trashed-source"),
      name: "Ouvrir",
    },
    {
      locator: trashCard.getByTestId("source-restore-actions-trashed-source"),
      name: "Restaurer",
    },
    {
      locator: trashCard.getByTestId("source-purge-actions-trashed-source"),
      name: "Supprimer définitivement",
    },
  ];
  for (const action of trashActions) {
    await expectIconOnly(action.locator, action.name);
    await expectHoverTooltip(page, action.locator, action.name);
  }
  await expectKeyboardFocusTooltips(
    page,
    trashCard.getByRole("link", { name: trashedSource.title }),
    trashActions,
  );
});
