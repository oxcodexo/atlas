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
  await expect(page).toHaveURL("http://127.0.0.1:8010/");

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

  await page.goto("/wiki");
  await page.getByTestId("wiki-search").fill(title);
  await page.getByRole("button", { name: "Search" }).click();
  const result = page.getByTestId(`wiki-result-${pageId}`);
  await expect(result).toBeVisible();
  await expect(result.getByText("Approved", { exact: true })).toBeVisible();
  await expect(result.getByText("Notes", { exact: true })).toBeVisible();
  await result.getByRole("link", { name: title }).click();
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
});
