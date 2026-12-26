import { expect, test, type Page } from "@playwright/test";

const THEME_TOKENS = [
  "background",
  "foreground",
  "card",
  "card-foreground",
  "popover",
  "popover-foreground",
  "primary",
  "primary-foreground",
  "secondary",
  "secondary-foreground",
  "muted",
  "muted-foreground",
  "accent",
  "accent-foreground",
  "destructive",
  "destructive-foreground",
  "destructive-soft",
  "warning",
  "warning-soft",
  "success",
  "success-soft",
  "border",
  "input",
  "ring",
  "sidebar",
  "sidebar-foreground",
  "sidebar-muted-foreground",
  "sidebar-accent",
  "sidebar-accent-foreground",
  "sidebar-border",
  "highlight",
];

const TEXT_PAIRS: Array<[string, string]> = [
  ["foreground", "background"],
  ["foreground", "card"],
  ["card-foreground", "card"],
  ["popover-foreground", "popover"],
  ["primary-foreground", "primary"],
  ["secondary-foreground", "secondary"],
  ["muted-foreground", "background"],
  ["muted-foreground", "card"],
  ["muted-foreground", "muted"],
  ["accent-foreground", "accent"],
  ["destructive", "destructive-soft"],
  ["destructive-foreground", "destructive"],
  ["warning", "warning-soft"],
  ["success", "success-soft"],
  ["primary", "background"],
  ["primary", "card"],
  ["sidebar-foreground", "sidebar"],
  ["sidebar-muted-foreground", "sidebar"],
  ["sidebar-accent-foreground", "sidebar-accent"],
  ["foreground", "highlight"],
];

const FOCUS_PAIRS: Array<[string, string]> = [
  ["ring", "background"],
  ["ring", "card"],
  ["ring", "sidebar"],
];

const SYSTEM_FONT_FAMILIES = new Set(
  [
    "ui-sans-serif",
    "system-ui",
    "-apple-system",
    "BlinkMacSystemFont",
    "Segoe UI",
    "Roboto",
    "Helvetica Neue",
    "Arial",
    "Noto Sans",
    "sans-serif",
    "Apple Color Emoji",
    "Segoe UI Emoji",
    "ui-monospace",
    "SFMono-Regular",
    "Menlo",
    "Monaco",
    "Consolas",
    "Liberation Mono",
    "Courier New",
    "monospace",
  ].map((family) => family.toLowerCase()),
);

function relativeLuminance(hex: string): number {
  const normalized = hex.trim().replace(/^#/, "");
  const expanded =
    normalized.length === 3
      ? normalized
          .split("")
          .map((part) => part + part)
          .join("")
      : normalized;
  if (!/^[0-9a-f]{6}$/i.test(expanded)) {
    throw new Error(`Expected a hex color token, received "${hex}"`);
  }
  const channels = [0, 2, 4].map((offset) =>
    parseInt(expanded.slice(offset, offset + 2), 16) / 255,
  );
  const [r, g, b] = channels.map((channel) =>
    channel <= 0.03928
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(first: string, second: string): number {
  const a = relativeLuminance(first);
  const b = relativeLuminance(second);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

async function setTheme(page: Page, mode: "light" | "dark") {
  await page.getByTestId("theme-menu").click();
  await page.getByTestId(`theme-${mode}`).click();
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", mode);
  await expect(html).toHaveAttribute("data-resolved-theme", mode);
}

async function readTokens(page: Page): Promise<Record<string, string>> {
  return page.evaluate((tokens) => {
    const styles = getComputedStyle(document.documentElement);
    const values: Record<string, string> = {};
    for (const token of tokens) {
      values[token] = styles.getPropertyValue(`--${token}`).trim();
    }
    values["shadow-card"] = styles.getPropertyValue("--shadow-card").trim();
    values["shadow-overlay"] = styles
      .getPropertyValue("--shadow-overlay")
      .trim();
    values.radius = styles.getPropertyValue("--radius").trim();
    return values;
  }, THEME_TOKENS);
}

test("preserves semantic theme tokens and keeps readable contrast in both themes", async ({
  page,
}) => {
  await page.goto("/login");

  const themeTokens: Record<string, Record<string, string>> = {};
  for (const mode of ["light", "dark"] as const) {
    await setTheme(page, mode);
    const tokens = await readTokens(page);
    for (const token of [
      ...THEME_TOKENS,
      "shadow-card",
      "shadow-overlay",
      "radius",
    ]) {
      expect(tokens[token], `--${token} in ${mode} theme`).not.toBe("");
    }
    themeTokens[mode] = tokens;

    for (const [foreground, background] of TEXT_PAIRS) {
      const ratio = contrastRatio(
        tokens[foreground],
        tokens[background],
      );
      expect(
        ratio,
        `${mode} contrast ${foreground} on ${background} (${ratio.toFixed(2)}:1)`,
      ).toBeGreaterThanOrEqual(4.5);
    }

    for (const [indicator, surface] of FOCUS_PAIRS) {
      const ratio = contrastRatio(tokens[indicator], tokens[surface]);
      expect(
        ratio,
        `${mode} focus contrast ${indicator} on ${surface} (${ratio.toFixed(2)}:1)`,
      ).toBeGreaterThanOrEqual(3);
    }
  }

  expect(themeTokens.light.primary).not.toBe(themeTokens.dark.primary);
  expect(themeTokens.light.background).not.toBe(themeTokens.dark.background);
});

test("uses only the system font stack and requests no font files or external assets", async ({
  page,
}) => {
  const requests: string[] = [];
  page.on("request", (request) => requests.push(request.url()));

  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "ATLAS" })).toBeVisible();

  const fontInfo = await page.evaluate(() => {
    const fontFamilies: string[] = [];
    for (const sheet of Array.from(document.styleSheets)) {
      let rules: CSSRuleList;
      try {
        rules = sheet.cssRules;
      } catch {
        continue;
      }
      for (const rule of Array.from(rules)) {
        if (rule instanceof CSSFontFaceRule) {
          fontFamilies.push(rule.cssText);
        }
      }
    }
    return {
      bodyFontFamily: getComputedStyle(document.body).fontFamily,
      fontFaceRules: fontFamilies,
    };
  });

  expect(fontInfo.fontFaceRules).toEqual([]);
  expect(fontInfo.bodyFontFamily.toLowerCase()).toContain("system-ui");
  const declaredFamilies = fontInfo.bodyFontFamily
    .split(",")
    .map((family) => family.trim().replace(/^["']|["']$/g, "").toLowerCase())
    .filter(Boolean);
  expect(declaredFamilies.length).toBeGreaterThan(0);
  for (const family of declaredFamilies) {
    expect(
      SYSTEM_FONT_FAMILIES.has(family),
      `non-system font family "${family}" in "${fontInfo.bodyFontFamily}"`,
    ).toBe(true);
  }

  for (const url of requests) {
    const parsed = new URL(url);
    expect(
      ["127.0.0.1", "localhost"].includes(parsed.hostname),
      `external request: ${url}`,
    ).toBe(true);
    expect(
      /\.(?:woff2?|ttf|otf|eot)(?:$|\?)/i.test(parsed.pathname),
      `font file requested: ${url}`,
    ).toBe(false);
  }
});

test("shared primitives show visible keyboard focus in both themes", async ({
  page,
}) => {
  await page.goto("/login");

  for (const mode of ["light", "dark"] as const) {
    await setTheme(page, mode);

    const username = page.getByLabel("Username");
    const before = await username.evaluate((element) => {
      const styles = getComputedStyle(element);
      return { boxShadow: styles.boxShadow, outline: styles.outlineStyle };
    });

    await page.keyboard.press("Escape");
    await page.locator("body").click({ position: { x: 5, y: 5 } });
    let focused = false;
    for (let index = 0; index < 12; index += 1) {
      await page.keyboard.press("Tab");
      const isUsername = await page.evaluate(
        () => document.activeElement?.id === "login-username",
      );
      if (isUsername) {
        focused = true;
        break;
      }
    }
    expect(focused, `keyboard can focus the Username field in ${mode}`).toBe(
      true,
    );

    const after = await username.evaluate((element) => {
      const styles = getComputedStyle(element);
      return {
        boxShadow: styles.boxShadow,
        outline: styles.outlineStyle,
        outlineWidth: styles.outlineWidth,
      };
    });
    expect(
      after.boxShadow !== before.boxShadow ||
        (after.outline !== "none" && after.outlineWidth !== "0px"),
      `visible focus indicator in ${mode} theme`,
    ).toBe(true);
  }
});
