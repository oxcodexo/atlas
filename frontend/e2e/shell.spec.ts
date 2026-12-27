import { expect, test, type Page } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");
}

test("sidebar navigation lists exactly the four destinations and updates page context", async ({
  page,
}) => {
  await signIn(page);

  await expect(page.getByTestId("sidebar")).toBeVisible();
  await expect(page.getByTestId("mobile-nav-trigger")).toBeHidden();

  const navigation = page.getByRole("navigation");
  await expect(navigation.getByRole("link")).toHaveText([
    "Sources",
    "Wiki",
    "System",
    "Settings",
  ]);
  await expect(page.getByTestId("page-context")).toHaveText("Wiki");

  const destinations = [
    { name: "Sources", url: /\/sources$/, context: "Sources" },
    { name: "Settings", url: /\/settings$/, context: "Settings" },
    { name: "System", url: /\/system$/, context: "System" },
    { name: "Wiki", url: /\/wiki$/, context: "Wiki" },
  ];

  for (const destination of destinations) {
    const link = navigation.getByRole("link", {
      name: destination.name,
      exact: true,
    });
    await link.click();
    await expect(page).toHaveURL(destination.url);
    await expect(page.getByTestId("page-context")).toHaveText(
      destination.context,
    );
    await expect(link).toHaveAttribute("aria-current", "page");
  }
});

test("the sidebar collapses into an accessible mobile drawer", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page);

  await expect(page.getByTestId("sidebar")).toBeHidden();
  const trigger = page.getByTestId("mobile-nav-trigger");
  await expect(trigger).toBeVisible();
  await expect(trigger).toHaveAttribute("aria-label", "Open navigation menu");

  await trigger.click();
  const drawer = page.getByRole("dialog", { name: "Main navigation" });
  await expect(drawer).toBeVisible();
  await expect(
    drawer.getByRole("button", { name: "Close navigation menu" }),
  ).toBeVisible();
  await expect(drawer.getByRole("navigation").getByRole("link")).toHaveText([
    "Sources",
    "Wiki",
    "System",
    "Settings",
  ]);

  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(trigger).toBeFocused();

  await trigger.click();
  await expect(drawer).toBeVisible();
  await drawer
    .getByRole("navigation")
    .getByRole("link", { name: "Sources", exact: true })
    .click();
  await expect(page).toHaveURL(/\/sources$/);
  await expect(drawer).toBeHidden();
  await expect(page.getByTestId("page-context")).toHaveText("Sources");
});

test("theme follows the system preference, persists per browser, and reacts to system changes", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/login");
  const html = page.locator("html");
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "system");
  await expect(html).toHaveAttribute("data-resolved-theme", "dark");

  await page.getByTestId("theme-menu").click();
  await page.getByTestId("theme-light").click();
  await expect(html).not.toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "light");
  await expect(html).toHaveAttribute("data-resolved-theme", "light");

  await page.reload();
  await expect(html).not.toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "light");

  await page.getByTestId("theme-menu").click();
  await page.getByTestId("theme-dark").click();
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "dark");

  await page.emulateMedia({ colorScheme: "light" });
  await page.reload();
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "dark");

  await page.getByTestId("theme-menu").click();
  await page.getByTestId("theme-system").click();
  await expect(html).not.toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "system");
  await expect(html).toHaveAttribute("data-resolved-theme", "light");

  await page.emulateMedia({ colorScheme: "dark" });
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-resolved-theme", "dark");

  await page.reload();
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "system");
});

test("a stored theme applies before the app bundle loads", async ({ page }) => {
  await page.goto("/login");
  await page.evaluate(() => {
    window.localStorage.setItem("atlas-theme", "dark");
  });
  await page.emulateMedia({ colorScheme: "light" });
  await page.route("**/assets/*.js", (route) => route.abort());
  await page.goto("/login", { waitUntil: "domcontentloaded" });

  const html = page.locator("html");
  await expect(html).toHaveClass(/dark/);
  await expect(html).toHaveAttribute("data-theme", "dark");
  await expect(html).toHaveAttribute("data-resolved-theme", "dark");
});

test("a skip link moves keyboard focus to the main content", async ({
  page,
}) => {
  await signIn(page);
  await page.reload();
  await expect(page.getByTestId("sidebar")).toBeVisible();

  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await expect(skipLink).toBeVisible();

  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
});

test("the compact top bar fits narrow viewports without overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await signIn(page);

  await expect(page.getByTestId("page-context")).toHaveText("Wiki");
  for (const testId of ["open-atlas", "theme-menu", "account-menu"]) {
    await expect(page.getByTestId(testId)).toBeVisible();
  }

  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth);

  const fits = await page.getByTestId("page-context").evaluate((element) => {
    const label = element.firstElementChild ?? element;
    return label.scrollWidth <= label.clientWidth;
  });
  expect(fits).toBe(true);
});

test("the top bar Open ATLAS link opens the configured Control UI without a gateway token", async ({
  page,
}) => {
  await signIn(page);

  const openAtlas = page.getByTestId("open-atlas");
  await expect(openAtlas).toBeVisible();
  await expect(openAtlas).toHaveAttribute(
    "href",
    "http://127.0.0.1:18789/chat/atlas",
  );
  await expect(openAtlas).toHaveAttribute("target", "_blank");
  expect(await openAtlas.getAttribute("href")).not.toContain("token");
});
