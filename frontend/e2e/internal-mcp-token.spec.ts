import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const SCOPES = [
  "atlas",
  "ada",
  "euler",
  "turing",
  "codd",
  "shannon",
  "berners",
] as const;

async function login(page: Page, expectedPath = "/wiki"): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(`http://127.0.0.1:8010${expectedPath}`);
}

test("internal MCP token management rejects unauthenticated callers and missing CSRF", async ({
  page,
}) => {
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/login$/);

  const unauthenticated = await page.request.get("/api/internal-mcp-token");
  expect(unauthenticated.status()).toBe(401);
  expect((await unauthenticated.json()).error.code).toBe("auth.unauthenticated");

  await login(page, "/settings");
  await expect(page.getByTestId("settings-internal-mcp-token")).toBeVisible();

  const noCsrf = await page.request.post("/api/internal-mcp-token/rotate");
  expect(noCsrf.status()).toBe(403);
  expect((await noCsrf.json()).error.code).toBe("auth.csrf_invalid");

  const listed = await page.request.get("/api/internal-mcp-token");
  expect(listed.status()).toBe(200);
  expect((await listed.json()).status).toBe("unconfigured");
});

test("owner generates, copies, rotates, and revokes the internal MCP token", async ({
  page,
}) => {
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await login(page);
  await page.goto("/settings");

  const section = page.getByTestId("settings-internal-mcp-token");
  await expect(section).toBeVisible();
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Not configured",
  );
  for (const scope of SCOPES) {
    await expect(
      page.getByTestId(`internal-mcp-token-scope-${scope}`),
    ).toBeVisible();
  }

  await page.getByTestId("internal-mcp-token-rotate").click();
  const secretPanel = page.getByTestId("internal-mcp-token-secret-panel");
  await expect(secretPanel).toBeVisible();
  const firstSecret = await page
    .getByTestId("internal-mcp-token-secret-value")
    .inputValue();
  expect(firstSecret).toMatch(/^atlas_mcp_/);
  await expect(page.getByTestId("internal-mcp-token-env-block")).toHaveText(
    `ATLAS_MCP_TOKEN=${firstSecret}`,
  );

  await page.getByTestId("internal-mcp-token-copy-secret").click();
  await expect(page.getByTestId("internal-mcp-token-copy-secret")).toHaveText(
    "Copied",
  );
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    firstSecret,
  );

  await page.getByTestId("internal-mcp-token-copy-env").click();
  await expect(page.getByTestId("internal-mcp-token-copy-env")).toHaveText(
    "Copied",
  );
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    `ATLAS_MCP_TOKEN=${firstSecret}`,
  );

  await page.getByTestId("internal-mcp-token-secret-dismiss").click();
  await expect(secretPanel).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(firstSecret);
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Active",
  );
  await expect(page.getByTestId("internal-mcp-token-masked")).toContainText(
    "atlas_mcp_",
  );

  await page.reload();
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Active",
  );
  await expect(
    page.getByTestId("internal-mcp-token-secret-panel"),
  ).toHaveCount(0);
  expect(await page.content()).not.toContain(firstSecret);

  await page.getByTestId("internal-mcp-token-rotate").click();
  const rotateDialog = page.getByTestId("internal-mcp-token-rotate-dialog");
  await expect(rotateDialog).toBeVisible();
  await expect(rotateDialog).toContainText("ATLAS_MCP_TOKEN");
  await page.getByTestId("internal-mcp-token-rotate-cancel").click();
  await expect(rotateDialog).toHaveCount(0);
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Active",
  );

  await page.getByTestId("internal-mcp-token-rotate").click();
  await page.getByTestId("internal-mcp-token-rotate-confirm").click();
  await expect(page.getByTestId("internal-mcp-token-secret-panel")).toBeVisible();
  const secondSecret = await page
    .getByTestId("internal-mcp-token-secret-value")
    .inputValue();
  expect(secondSecret).toMatch(/^atlas_mcp_/);
  expect(secondSecret).not.toBe(firstSecret);
  await page.getByTestId("internal-mcp-token-secret-dismiss").click();

  await page.getByTestId("internal-mcp-token-revoke").click();
  const revokeDialog = page.getByTestId("internal-mcp-token-revoke-dialog");
  await expect(revokeDialog).toBeVisible();
  await expect(revokeDialog).toContainText("takes effect immediately");
  await page.getByTestId("internal-mcp-token-revoke-cancel").click();
  await expect(revokeDialog).toHaveCount(0);
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Active",
  );

  await page.getByTestId("internal-mcp-token-revoke").click();
  await page.getByTestId("internal-mcp-token-revoke-confirm").click();
  await expect(revokeDialog).toHaveCount(0);
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Revoked",
  );
  await expect(page.getByTestId("internal-mcp-token-revoke")).toHaveCount(0);
  await expect(page.getByTestId("internal-mcp-token-rotate")).toHaveText(
    "Generate token",
  );

  await page.reload();
  await expect(page.getByTestId("internal-mcp-token-status")).toHaveText(
    "Revoked",
  );
  expect(await page.content()).not.toContain(secondSecret);
});
