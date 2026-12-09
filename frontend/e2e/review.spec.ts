import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("seeded draft shows a diff and can be approved end to end", async ({
  page,
}) => {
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

  await page.getByRole("link", { name: "Review" }).click();
  await expect(
    page.getByRole("heading", { name: "Review queue" }),
  ).toBeVisible();

  await page.getByTestId("review-seed").click();
  await expect(page.getByTestId("review-notice")).toContainText(
    "Demo draft added",
  );
  await expect(page.getByTestId("review-items")).toContainText(
    "Review queue demo",
  );
  await expect(page.getByTestId("review-diff")).toContainText("Recursion");
  await expect(page.getByTestId("review-evidence-block")).toHaveCount(0);

  await page.getByTestId("review-reason").fill("Verified in the demo.");
  await page.getByTestId("review-approve").click();
  await expect(page.getByTestId("review-notice")).toContainText("Approved");

  await page.goto("/wiki/ada.concept.review-queue-demo");
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Review queue demo",
  );
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
});

test("requests changes with a reason from the review queue", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/");

  await page.getByRole("link", { name: "Review" }).click();
  await expect(
    page.getByRole("heading", { name: "Review queue" }),
  ).toBeVisible();

  await page.getByTestId("review-seed").click();
  await expect(page.getByTestId("review-notice")).toContainText(
    "Demo draft added",
  );

  await page.getByTestId("review-request-changes").click();
  await expect(page.getByTestId("review-detail")).toContainText(
    "A reason is required",
  );

  await page.getByTestId("review-reason").fill("Add a worked example.");
  await page.getByTestId("review-request-changes").click();
  await expect(page.getByTestId("review-notice")).toContainText(
    "Changes requested",
  );
});
