import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("the connect page is public, complete, and free of secrets", async ({
  page,
}) => {
  const info = await (await page.request.get("/api/connect")).json();

  await page.goto("/connect");
  await expect(page).toHaveURL(/\/connect$/);
  for (const client of [
    "chatgpt",
    "claude",
    "claude-code",
    "opencode",
    "grok",
    "generic",
  ]) {
    await expect(page.getByTestId(`connect-client-${client}`)).toBeVisible();
  }
  await expect(page.getByTestId("connect-mcp-url")).toHaveText(info.mcp_url);
  await expect(page.getByTestId("connect-prompt")).toHaveText(info.prompt);
  const access = page.getByTestId("connect-access");
  await expect(access).toContainText("once per connection");
  await expect(access).toContainText("requires reauthorization");
  await expect(access).toContainText("ends all connections");
  await expect(page.locator("body")).not.toContainText("atlas_fk_");
});

test("a new key comes with a secret-free copyable prompt", async ({ page }) => {
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/wiki$/);
  await page.goto("/settings");

  await page.getByTestId("friend-key-label").fill("Prompt check");
  await page.getByTestId("friend-key-course-ada").check();
  await page.getByTestId("friend-key-create-submit").click();
  const secret = await page.getByTestId("friend-key-secret-value").inputValue();
  const info = await (await page.request.get("/api/connect")).json();

  await expect(page.getByTestId("friend-key-prompt")).toHaveText(info.prompt);
  await expect(page.getByTestId("friend-key-prompt")).not.toContainText(secret);
  await expect(page.getByTestId("friend-key-connection-block")).toContainText(
    `MCP endpoint: ${info.mcp_url}`,
  );
  await page.getByTestId("friend-key-copy-prompt").click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    info.prompt,
  );
  await expect(page.getByTestId("friend-key-access-note")).toContainText(
    "once per connection",
  );
});
