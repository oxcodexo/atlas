import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { studySessionUrl } from "../src/controlUi";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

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

test("login lands on Wiki and the shell links to the stable loopback session", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const navigation = page.getByRole("navigation");
  await expect(navigation.getByRole("link")).toHaveText([
    "Sources",
    "Wiki",
    "System",
    "Settings",
  ]);
  for (const name of ["Dashboard", "Review", "Quizzes", "Progress", "Search"]) {
    await expect(
      navigation.getByRole("link", { name, exact: true }),
    ).toHaveCount(0);
  }

  const openAtlas = page.getByTestId("open-atlas");
  await expect(openAtlas).toBeVisible();
  await expect(openAtlas).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
  await expect(openAtlas).toHaveAttribute("target", "_blank");
  expect(await openAtlas.getAttribute("href")).not.toContain("token");
});

test("Open ATLAS follows loopback and Tailscale-style browser origins", () => {
  expect(
    studySessionUrl({ protocol: "http:", hostname: "127.0.0.1" }),
  ).toBe("http://127.0.0.1:18789/chat/atlas");
  expect(
    studySessionUrl({ protocol: "http:", hostname: "localhost" }),
  ).toBe("http://localhost:18789/chat/atlas");
  expect(
    studySessionUrl({
      protocol: "https:",
      hostname: "atlas-node.tailnet.ts.net",
    }),
  ).toBe("https://atlas-node.tailnet.ts.net:8443/chat/atlas");
  expect(
    studySessionUrl(
      { protocol: "https:", hostname: "atlas-node.tailnet.ts.net" },
      "Help me study: ADA & more",
    ),
  ).toBe(
    "https://atlas-node.tailnet.ts.net:8443/chat/atlas?draft=Help%20me%20study%3A%20ADA%20%26%20more",
  );
});

test("Tailscale-style HTTPS origin renders the pinned Control UI port", async ({
  browser,
}) => {
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const page = await context.newPage();
  const dist = fileURLToPath(new URL("../dist/", import.meta.url));

  await page.route("https://atlas-node.tailnet.ts.net/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/auth/session") {
      await route.fulfill({
        json: {
          user: { id: 1, username: "student", language: "en" },
          csrf_token: "tailscale-e2e-csrf",
          expires_at: "2099-01-01T00:00:00Z",
        },
      });
      return;
    }
    if (url.pathname.startsWith("/api/")) {
      await route.fulfill({
        status: 404,
        json: { error: { code: "http.not_found", message: "Not found." } },
      });
      return;
    }
    if (url.pathname.startsWith("/assets/")) {
      await route.fulfill({ path: path.join(dist, url.pathname.slice(1)) });
      return;
    }
    await route.fulfill({ path: path.join(dist, "index.html") });
  });

  await page.goto("https://atlas-node.tailnet.ts.net/");
  await expect(page.getByTestId("open-atlas")).toHaveAttribute(
    "href",
    "https://atlas-node.tailnet.ts.net:8443/chat/atlas",
  );
  await expect(page.getByTestId("chat-moved-open-atlas")).toHaveAttribute(
    "href",
    "https://atlas-node.tailnet.ts.net:8443/chat/atlas",
  );

  await page.goto("https://atlas-node.tailnet.ts.net/system");
  await expect(page.getByTestId("system-open-atlas")).toHaveAttribute(
    "href",
    "https://atlas-node.tailnet.ts.net:8443/chat/atlas",
  );
  await expect(page.getByTestId("system-open-router")).toHaveCount(0);
  await context.close();
});

test("anonymous old dashboard URL lands on Wiki after sign-in", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
});

test("System merges operations, links Approvals, and shows the server pending count", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);
  await page.route(/\/api\/review\/pending-count$/, async (route) => {
    await route.fulfill({ json: { pending_count: 7 } });
  });

  await page.goto("/system");
  await expect(
    page.getByRole("heading", { name: "System", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("system-quick-links")).toContainText(
    "Quick links",
  );
  await expect(page.getByTestId("system-open-atlas")).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
  await expect(page.getByTestId("system-open-router")).toHaveAttribute(
    "href",
    "http://127.0.0.1:20128",
  );
  await expect(page.getByTestId("pending-approvals-badge")).toHaveText("7");
  await expect(page.getByTestId("chat-cloud-warning")).toContainText(
    "cloud-bound",
  );

  await expect(page.getByTestId("doctor-panel")).toBeVisible();
  await expect(page.getByTestId("backups-panel")).toBeVisible();
  await expect(page.getByText("Recent audit events")).toBeVisible();
  await expect(page.getByText("Model usage (30 days)")).toBeVisible();
  await expect(page.getByText("What already works")).toHaveCount(0);

  await page.getByTestId("system-approvals-link").click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();
});

test("legacy routes redirect or point to ATLAS chat", async ({ page }) => {
  await signIn(page);
  await useEnglish(page);

  await page.goto("/review");
  await expect(page).toHaveURL("http://127.0.0.1:8010/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();

  for (const legacy of [
    { path: "/", heading: "Dashboard" },
    { path: "/quizzes", heading: "Quizzes" },
    { path: "/quizzes/quiz-e2e-1", heading: "Quizzes" },
    { path: "/progress", heading: "Progress" },
    { path: "/progress/concepts/ada.concept.recursion", heading: "Progress" },
  ]) {
    await page.goto(legacy.path);
    await expect(page).toHaveURL(`http://127.0.0.1:8010${legacy.path}`);
    await expect(page.getByTestId("chat-moved-notice")).toContainText(
      "This lives in ATLAS chat",
    );
    await expect(
      page.getByRole("heading", { name: legacy.heading, exact: true }),
    ).toBeVisible();
    await expect(page.getByTestId("chat-moved-open-atlas")).toHaveAttribute(
      "href",
      "http://127.0.0.1:18789/chat/atlas",
    );
  }
});
