#!/usr/bin/env node
/*
 * Control UI smoke test for the OpenClaw ADA tutor.
 *
 * This drives the real Control UI in Chromium: connect with the gateway token,
 * start a fresh ADA session, ask a French question about the fixture source,
 * and follow the citation link into the authenticated study-app viewer. It is
 * intentionally a separate script from the API-level smoke test so the browser
 * step can fail on UI changes without hiding the backend proof.
 *
 * Run from the repository root:
 *
 *     node scripts/smoke_openclaw_control_ui.cjs
 */

const fs = require("fs");
const path = require("path");
const { chromium } = require("../frontend/node_modules/playwright");

const ROOT = path.resolve(__dirname, "..");
const QUESTION =
  "D'après la source « ADA smoke fixture », qu'est-ce qu'une liste chaînée ? " +
  "Cite le titre, la page et le lien du visualiseur.";
const EXPECTED_TEXT = "Une liste chainee stocke des noeuds relies.";

function loadDotenv() {
  const envPath = path.join(ROOT, ".env");
  if (!fs.existsSync(envPath)) return;
  for (const rawLine of fs.readFileSync(envPath, "utf8").split("\n")) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const separator = line.indexOf("=");
    const key = line.slice(0, separator).trim();
    const value = line.slice(separator + 1).trim().replace(/^['"]|['"]$/g, "");
    if (!(key in process.env)) process.env[key] = value;
  }
}

function parseArgs() {
  const args = {
    gatewayUrl: process.env.OPENCLAW_GATEWAY_URL || "http://127.0.0.1:18789",
    studyUrl: process.env.ATLAS_STUDY_URL || "http://127.0.0.1:8000",
    timeout: 240_000,
  };
  const argv = process.argv.slice(2);
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === "--gateway-url") args.gatewayUrl = argv[++index];
    else if (argv[index] === "--study-url") args.studyUrl = argv[++index];
    else if (argv[index] === "--timeout") args.timeout = Number(argv[++index]);
    else throw new Error(`unknown argument: ${argv[index]}`);
  }
  return args;
}

function fail(message) {
  console.error(`FAIL: ${message}`);
  process.exitCode = 1;
}

function ok(message) {
  console.log(`ok   ${message}`);
}

async function signInToStudy(page, studyUrl, password) {
  await page.goto(studyUrl, { waitUntil: "domcontentloaded" });
  // The SPA resolves the session after the first paint and then redirects.
  await page.waitForURL(/\/login/, { timeout: 15_000 }).catch(() => {});
  if (page.url().includes("/login")) {
    await page.getByLabel("Username").fill(process.env.ATLAS_ADMIN_USERNAME || "student");
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL((url) => !url.pathname.includes("/login"), {
      timeout: 30_000,
    });
    ok("signed in to the study app");
  } else {
    ok("study app session is already authenticated");
  }
}

async function connectControlUi(page, gatewayUrl, token) {
  await page.goto(gatewayUrl, { waitUntil: "domcontentloaded" });
  const secret = page.getByPlaceholder("Paste the token or type the password");
  await Promise.race([
    secret.waitFor({ state: "visible", timeout: 15_000 }).catch(() => {}),
    page.waitForURL(/\/chat\//, { timeout: 15_000 }).catch(() => {}),
  ]);
  if (await secret.isVisible().catch(() => false)) {
    await secret.fill(token);
    await page.getByRole("button", { name: "Connect" }).click();
  }
  await page.getByRole("link", { name: "New session" }).first().waitFor({
    state: "visible",
    timeout: 30_000,
  });
  ok("connected to the OpenClaw Control UI");
}

async function main() {
  loadDotenv();
  const args = parseArgs();
  const token = process.env.OPENCLAW_GATEWAY_TOKEN;
  let password = process.env.ATLAS_E2E_PASSWORD;
  if (!password) {
    const passwordFile = path.join(ROOT, "secrets", "admin_password.txt");
    if (fs.existsSync(passwordFile)) {
      password = fs.readFileSync(passwordFile, "utf8").trim();
    }
  }
  if (!token) throw new Error("OPENCLAW_GATEWAY_TOKEN is not set in .env");
  if (!password) {
    throw new Error("set ATLAS_E2E_PASSWORD or provide secrets/admin_password.txt");
  }

  const browser = await chromium.launch();
  const context = await browser.newContext();
  const page = await context.newPage();
  try {
    await signInToStudy(page, args.studyUrl, password);
    await connectControlUi(page, args.gatewayUrl, token);

    await page.getByRole("link", { name: "New session" }).first().click();
    await page.waitForURL(/\/new\?agent=ada/, { timeout: 30_000 });
    const composer = page.getByRole("textbox", {
      name: "What should this session work on?",
    });
    await composer.fill(QUESTION);
    await composer.press("Enter");

    // Scope the wait to the fixture citation: older sessions can leave their
    // own source links in the sidebar DOM while the new answer is streaming.
    const citation = page
      .locator('a[href*="/sources/"]')
      .filter({ hasText: "ADA smoke fixture" })
      .first();
    await citation.waitFor({ state: "visible", timeout: args.timeout });
    const href = await citation.getAttribute("href");
    const label = (await citation.innerText()).trim();
    if (!href || !href.includes("/sources/") || !href.includes("page=1")) {
      throw new Error(`Control UI citation is not a page link: ${href}`);
    }
    if (!/ADA smoke fixture/i.test(label) || !/\bp\.\s*1\b/i.test(label)) {
      throw new Error(`citation label is not titled and paged: ${label}`);
    }
    ok(`Control UI produced a cited answer: ${label}`);

    const viewer = await context.newPage();
    await viewer.goto(href, { waitUntil: "domcontentloaded" });
    // The viewer can render the same text in both its extracted-text panel and
    // its page text layer, so only the first visible match is significant.
    await viewer
      .getByText(EXPECTED_TEXT, { exact: false })
      .first()
      .waitFor({ state: "visible", timeout: 30_000 });
    if (!viewer.url().includes("/sources/") || !viewer.url().includes("page=1")) {
      throw new Error(`viewer did not open the cited page: ${viewer.url()}`);
    }
    ok("citation opens the authenticated source viewer at the cited page");
    console.log(`     ${href}`);

    await page.screenshot({
      path: path.join("/tmp/opencode", "control-ui-smoke.png"),
      fullPage: true,
    });
  } catch (error) {
    await page
      .screenshot({
        path: path.join("/tmp/opencode", "control-ui-smoke-failure.png"),
        fullPage: true,
      })
      .catch(() => {});
    throw error;
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  fail(error && error.stack ? error.stack : String(error));
});
