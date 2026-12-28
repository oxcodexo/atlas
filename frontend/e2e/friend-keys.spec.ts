import { createHash } from "node:crypto";

import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const COURSES = [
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

test("friend key management rejects unauthenticated callers and missing CSRF", async ({
  page,
}) => {
  await page.goto("/settings");
  await expect(page).toHaveURL(/\/login$/);

  const unauthenticated = await page.request.get("/api/friend-keys");
  expect(unauthenticated.status()).toBe(401);
  expect((await unauthenticated.json()).error.code).toBe("auth.unauthenticated");

  await login(page, "/settings");
  await expect(page.getByTestId("settings-friend-keys")).toBeVisible();

  const noCsrf = await page.request.post("/api/friend-keys", {
    data: { label: "No CSRF", course_scopes: ["ada"] },
  });
  expect(noCsrf.status()).toBe(403);
  expect((await noCsrf.json()).error.code).toBe("auth.csrf_invalid");

  const listed = await page.request.get("/api/friend-keys");
  expect(listed.status()).toBe(200);
  const items = (await listed.json()).items as Array<{ label: string }>;
  expect(items.some((item) => item.label === "No CSRF")).toBe(false);
});

test("owner creates, copies, edits, and revokes a friend API key", async ({
  page,
}) => {
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await login(page);
  await page.goto("/settings");

  const section = page.getByTestId("settings-friend-keys");
  await expect(section).toBeVisible();
  await expect(page.getByTestId("settings-ingestion")).toBeVisible();
  await expect(page.getByTestId("friend-key-create-panel")).toBeVisible();

  await page.getByTestId("friend-key-label").fill("Alice laptop");
  await page.getByTestId("friend-key-create-submit").click();
  await expect(page.getByTestId("friend-key-create-error")).toContainText(
    "Choose at least one course",
  );

  await page.getByTestId("friend-key-all-courses").check();
  for (const course of COURSES) {
    await expect(page.getByTestId(`friend-key-course-${course}`)).toBeChecked();
  }
  await page.getByTestId("friend-key-note").fill("Study group laptop");
  await page.getByTestId("friend-key-expiry").fill("2030-12-31T12:30");
  await page.getByTestId("friend-key-create-submit").click();

  const secretPanel = page.getByTestId("friend-key-secret-panel");
  await expect(secretPanel).toBeVisible();
  await expect(secretPanel).toContainText("Alice laptop");
  const secret = await page.getByTestId("friend-key-secret-value").inputValue();
  expect(secret).toMatch(/^atlas_fk_/);
  expect(secret.length).toBeGreaterThan(40);

  await page.getByTestId("friend-key-copy-secret").click();
  await expect(page.getByTestId("friend-key-copy-secret")).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(secret);

  const connectionBlock = await page
    .getByTestId("friend-key-connection-block")
    .textContent();
  expect(connectionBlock).toContain(secret);
  expect(connectionBlock).toContain("/mcp");
  expect(connectionBlock).toContain(`Authorization header: Bearer ${secret}`);
  for (const course of COURSES) {
    expect(connectionBlock).toContain(course.toUpperCase());
  }
  await page.getByTestId("friend-key-copy-block").click();
  await expect(page.getByTestId("friend-key-copy-block")).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    connectionBlock,
  );

  await page.getByTestId("friend-key-secret-dismiss").click();
  await expect(secretPanel).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(secret);

  const row = page
    .getByTestId("friend-key-row")
    .filter({ hasText: "Alice laptop" });
  await expect(row).toBeVisible();
  await expect(row.getByTestId("friend-key-status")).toHaveText("Active");
  const masked = await row.getByTestId("friend-key-masked").textContent();
  expect(masked).toContain("atlas_fk_");
  expect(masked).not.toContain(secret);
  await expect(row).toContainText("Study group laptop");
  for (const course of COURSES) {
    await expect(
      row.getByTestId(`friend-key-course-badge-${course}`),
    ).toBeVisible();
  }
  await expect(row.getByTestId("friend-key-expiry-value")).not.toHaveText(
    "No expiry",
  );
  await expect(row.getByTestId("friend-key-last-used-value")).toHaveText(
    "Never used",
  );

  await page.reload();
  await expect(page.getByTestId("settings-friend-keys")).toBeVisible();
  const persistedRow = page
    .getByTestId("friend-key-row")
    .filter({ hasText: "Alice laptop" });
  await expect(persistedRow).toBeVisible();
  await expect(page.getByTestId("friend-key-secret-panel")).toHaveCount(0);
  expect(await page.content()).not.toContain(secret);

  await persistedRow.getByTestId("friend-key-edit").click();
  const editDialog = page.getByTestId("friend-key-edit-dialog");
  await expect(editDialog).toBeVisible();
  const editWarnings = page.getByTestId("friend-key-edit-warnings");
  await expect(editWarnings).toContainText("takes effect immediately");
  await expect(editWarnings).toContainText("requires reauthorization");

  await page.getByTestId("friend-key-edit-label").fill("Alice phone");
  for (const course of COURSES.slice(1)) {
    await page.getByTestId(`friend-key-edit-course-${course}`).uncheck();
  }
  await expect(page.getByTestId("friend-key-edit-course-ada")).toBeChecked();
  await page.getByTestId("friend-key-edit-expiry").fill("");
  await page.getByTestId("friend-key-edit-save").click();
  await expect(editDialog).toHaveCount(0);

  const editedRow = page
    .getByTestId("friend-key-row")
    .filter({ hasText: "Alice phone" });
  await expect(editedRow).toBeVisible();
  await expect(editedRow.getByTestId("friend-key-course-badge-ada")).toBeVisible();
  await expect(
    editedRow.getByTestId("friend-key-course-badge-euler"),
  ).toHaveCount(0);
  await expect(editedRow.getByTestId("friend-key-expiry-value")).toHaveText(
    "No expiry",
  );

  await editedRow.getByTestId("friend-key-edit").click();
  await expect(page.getByTestId("friend-key-edit-warnings")).toContainText(
    "Widening courses requires reauthorization",
  );
  await page.getByTestId("friend-key-edit-course-euler").check();
  await page.getByTestId("friend-key-edit-expiry").fill("2031-01-02T08:15");
  await page.getByTestId("friend-key-edit-save").click();
  await expect(editDialog).toHaveCount(0);
  await expect(
    editedRow.getByTestId("friend-key-course-badge-euler"),
  ).toBeVisible();
  await expect(editedRow.getByTestId("friend-key-expiry-value")).not.toHaveText(
    "No expiry",
  );

  await editedRow.getByTestId("friend-key-revoke").click();
  const revokeDialog = page.getByTestId("friend-key-revoke-dialog");
  await expect(revokeDialog).toBeVisible();
  const revokeWarnings = page.getByTestId("friend-key-revoke-warnings");
  await expect(revokeWarnings).toContainText("next request");
  await expect(revokeWarnings).toContainText("OAuth connections");
  await page.getByTestId("friend-key-revoke-cancel").click();
  await expect(revokeDialog).toHaveCount(0);
  await expect(editedRow.getByTestId("friend-key-status")).toHaveText("Active");

  await editedRow.getByTestId("friend-key-revoke").click();
  await page.getByTestId("friend-key-revoke-confirm").click();
  await expect(page.getByTestId("friend-key-revoke-dialog")).toHaveCount(0);
  await expect(editedRow.getByTestId("friend-key-status")).toHaveText(
    "Revoked",
  );
  await expect(editedRow.getByTestId("friend-key-edit")).toHaveCount(0);
  await expect(editedRow.getByTestId("friend-key-revoke")).toHaveCount(0);
  await expect(editedRow.getByTestId("friend-key-revoked-value")).toBeVisible();

  await page.reload();
  const revokedRow = page
    .getByTestId("friend-key-row")
    .filter({ hasText: "Alice phone" });
  await expect(revokedRow.getByTestId("friend-key-status")).toHaveText(
    "Revoked",
  );
  expect(await page.content()).not.toContain(secret);
});

test("extending an expired key does not revive old OAuth connections", async ({
  page,
}) => {
  await login(page);
  await page.goto("/settings");
  const label = `Expiring key ${Date.now()}`;

  await page.getByTestId("friend-key-label").fill(label);
  await page.getByTestId("friend-key-course-ada").check();
  await page.getByTestId("friend-key-expiry").fill("2031-01-01T00:00");
  await page.getByTestId("friend-key-create-submit").click();
  await expect(page.getByTestId("friend-key-secret-panel")).toBeVisible();
  const secret = await page.getByTestId("friend-key-secret-value").inputValue();
  await page.getByTestId("friend-key-secret-dismiss").click();
  const refreshToken = await connectClient(page, secret);

  const row = page.getByTestId("friend-key-row").filter({ hasText: label });
  await expect(row).toBeVisible();
  await expect(row.getByTestId("friend-key-status")).toHaveText("Active");
  await row.getByTestId("friend-key-connections-toggle").click();
  await expect(row.getByTestId("friend-key-connection")).toHaveCount(1);

  const refresh = () =>
    page.request.post("/token", {
      form: {
        grant_type: "refresh_token",
        client_id: "atlas_client_e2e",
        refresh_token: refreshToken,
      },
    });

  await row.getByTestId("friend-key-edit").click();
  await page.getByTestId("friend-key-edit-expiry").fill("2020-01-01T00:00");
  await page.getByTestId("friend-key-edit-save").click();
  await expect(row.getByTestId("friend-key-status")).toHaveText("Expired");
  await expect(
    row.getByTestId("friend-key-connections-toggle"),
  ).toHaveCount(0);
  expect((await refresh()).status()).toBe(400);

  await row.getByTestId("friend-key-edit").click();
  await page.getByTestId("friend-key-edit-expiry").fill("2031-06-01T10:00");
  await page.getByTestId("friend-key-edit-save").click();
  // Direct key use is reactivated, but the old OAuth connection stays dead.
  await expect(row.getByTestId("friend-key-status")).toHaveText("Active");
  expect((await refresh()).status()).toBe(400);
  await row.getByTestId("friend-key-connections-toggle").click();
  await expect(row.getByTestId("friend-key-connection")).toHaveCount(0);
  await expect(row.getByTestId("friend-key-connections")).toContainText(
    "No active OAuth connections",
  );
});

async function connectClient(page: Page, key: string): Promise<string> {
  const redirectUri = "http://127.0.0.1:8010/e2e-callback";
  const verifier = "e2e-verifier-".repeat(5);
  const challenge = createHash("sha256").update(verifier).digest("base64url");
  const hidden = (html: string) =>
    Object.fromEntries(
      [...html.matchAll(/type="hidden" name="([^"]+)" value="([^"]*)"/g)].map(
        (match) => [match[1], match[2]],
      ),
    );
  const authorize = await page.request.get("/authorize", {
    params: {
      response_type: "code",
      client_id: "atlas_client_e2e",
      redirect_uri: redirectUri,
      code_challenge: challenge,
      code_challenge_method: "S256",
    },
  });
  const review = await page.request.post("/consent", {
    form: { ...hidden(await authorize.text()), api_key: key },
  });
  const approved = await page.request.post("/consent", {
    form: { ...hidden(await review.text()), decision: "approve" },
    maxRedirects: 0,
  });
  const code = new URL(approved.headers()["location"]).searchParams.get("code");
  const token = await page.request.post("/token", {
    form: {
      grant_type: "authorization_code",
      client_id: "atlas_client_e2e",
      code: code ?? "",
      redirect_uri: redirectUri,
      code_verifier: verifier,
    },
  });
  expect(token.status()).toBe(200);
  return (await token.json()).refresh_token;
}

test("owner revokes one OAuth connection from Settings", async ({ page }) => {
  await login(page);
  await page.goto("/settings");
  const label = `Connected key ${Date.now()}`;
  await page.getByTestId("friend-key-label").fill(label);
  await page.getByTestId("friend-key-course-ada").check();
  await page.getByTestId("friend-key-create-submit").click();
  const secret = await page.getByTestId("friend-key-secret-value").inputValue();
  const first = await connectClient(page, secret);
  const second = await connectClient(page, secret);

  const row = page.getByTestId("friend-key-row").filter({ hasText: label });
  await row.getByTestId("friend-key-connections-toggle").click();
  const connections = row.getByTestId("friend-key-connection");
  await expect(connections).toHaveCount(2);
  await expect(connections.first()).toContainText("E2E client");
  await expect(row.getByTestId("friend-key-connections")).toContainText(
    "authorize again",
  );

  // Newest first, so this revokes the second connection.
  const revoke = connections.first().getByTestId("friend-key-connection-revoke");
  await revoke.click();
  await expect(revoke).toHaveText("Confirm revoke");
  await revoke.click();
  await expect(connections).toHaveCount(1);
  await expect(row.getByTestId("friend-key-status")).toHaveText("Active");

  const refresh = (token: string) =>
    page.request.post("/token", {
      form: {
        grant_type: "refresh_token",
        client_id: "atlas_client_e2e",
        refresh_token: token,
      },
    });
  expect((await refresh(second)).status()).toBe(400);
  expect((await refresh(first)).status()).toBe(200);
});
