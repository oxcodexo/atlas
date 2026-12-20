import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const baseSource = {
  document_id: "sensitivity-document",
  course: "ada",
  kind: "notes",
  title: "Private ADA notes",
  filename: "private-notes.pdf",
  media_type: "application/pdf",
  format: "pdf",
  sha256: "d".repeat(64),
  size_bytes: 2048,
  version: 1,
  status: "ready",
  page_count: 1,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
  archived_at: null,
  job: null,
};

const courseSource = {
  ...baseSource,
  id: "sensitivity-course-source",
  sensitivity: "course",
  title: "ADA course slides",
  filename: "ada-slides.pdf",
};

const personalSource = {
  ...baseSource,
  id: "sensitivity-personal-source",
  sensitivity: "personal",
};

const restrictedSource = {
  ...baseSource,
  id: "sensitivity-restricted-source",
  sensitivity: "restricted",
  title: "ADA restricted answer key",
  filename: "answer-key.pdf",
};

test("sensitivity badges and the cloud-chat warning are visible to the owner", async ({
  page,
}) => {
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

  await page.goto("/system");
  await expect(page.getByTestId("chat-cloud-warning")).toContainText(
    "cloud-bound",
  );

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: { items: [courseSource, personalSource, restrictedSource] },
      });
      return;
    }
    await route.continue();
  });
  await page.route(/\/api\/sources\/sensitivity-personal-source$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { ...personalSource, pages: [] } });
      return;
    }
    await route.continue();
  });

  await page.goto("/sources");
  await expect(
    page.getByTestId(`source-sensitivity-${courseSource.id}`),
  ).toHaveText("Course");
  await expect(
    page.getByTestId(`source-sensitivity-${personalSource.id}`),
  ).toHaveText("Personal");
  await expect(
    page.getByTestId(`source-sensitivity-${restrictedSource.id}`),
  ).toHaveText("Restricted");

  await page.getByTestId("add-sources-button").click();
  const dialog = page.getByTestId("add-sources-dialog");
  await expect(dialog).toBeVisible();
  await page.getByTestId("batch-default-sensitivity").selectOption("personal");
  await expect(page.getByTestId("batch-sensitivity-warning")).toContainText(
    "never sent to 9Router",
  );
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await page.getByRole("link", { name: personalSource.title }).click();
  await expect(page.getByTestId("viewer-source-sensitivity")).toHaveText(
    "Personal",
  );
  await expect(page.getByTestId("viewer-sensitivity-warning")).toContainText(
    "stays on this machine",
  );
});
