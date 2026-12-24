import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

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
