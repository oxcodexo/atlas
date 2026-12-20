import { expect, test, type Page, type Route } from "@playwright/test";

import type {
  SourceBatch,
  SourceBatchDuplicate,
  SourceBatchError,
  SourceBatchItem,
  SourceBatchState,
  SourceCourse,
  SourceFormat,
  SourceKind,
  SourceSensitivity,
} from "../src/api";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";
const batchId = "batch-e2e";
const timestamp = "2026-12-17T10:00:00Z";

function makeItem(
  id: string,
  filename: string,
  title: string,
  course: SourceCourse,
  kind: SourceKind,
  sensitivity: SourceSensitivity,
  format: SourceFormat,
  state: Extract<SourceBatchState, "queued" | "converting" | "ready" | "failed">,
  progress: number,
  error: SourceBatchError | null = null,
): SourceBatchItem {
  const jobStatus =
    state === "ready"
      ? "succeeded"
      : state === "failed"
        ? "failed"
        : state === "converting"
          ? "running"
          : "queued";
  const stage =
    state === "ready"
      ? "done"
      : state === "converting"
        ? "converting"
        : state === "queued"
          ? "queued"
          : null;
  const status =
    state === "ready"
      ? "ready"
      : state === "failed"
        ? "failed"
        : state === "converting"
          ? "processing"
          : "queued";
  return {
    id,
    batch_id: batchId,
    position: Number(id.split("-").pop()),
    filename,
    title,
    course,
    kind,
    sensitivity,
    media_type: "application/octet-stream",
    format,
    sha256: "a".repeat(64),
    size_bytes: 1024,
    status,
    state,
    progress,
    stage,
    retryable: state === "failed",
    error,
    duplicate: null,
    source_id: `source-${id}`,
    source: null,
    job: {
      id: `job-${id}`,
      kind: "source.ingest",
      status: jobStatus,
      progress,
      stage,
      attempts: state === "failed" ? 1 : 0,
      max_attempts: 3,
      last_error: error?.message ?? null,
      created_at: timestamp,
      started_at: state === "queued" ? null : timestamp,
      finished_at: state === "ready" || state === "failed" ? timestamp : null,
    },
  };
}

function makeBatch(
  items: SourceBatchItem[],
  options: {
    completed?: boolean;
    draftPrompt?: string | null;
    status?: SourceBatch["status"];
  } = {},
): SourceBatch {
  const completed = options.completed ?? false;
  const readyCount = items.filter((item) => item.state === "ready").length;
  const failedCount = items.filter((item) => item.state === "failed").length;
  const inFlightCount = items.filter(
    (item) => item.state === "queued" || item.state === "converting",
  ).length;
  return {
    id: batchId,
    default_course: "euler",
    default_sensitivity: "personal",
    status: options.status ?? (completed ? "completed" : "processing"),
    completed,
    total_count: items.length,
    ready_count: readyCount,
    failed_count: failedCount,
    in_flight_count: inFlightCount,
    draft_prompt: options.draftPrompt ?? null,
    created_at: timestamp,
    updated_at: timestamp,
    items,
  };
}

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

function errorBody(code: string) {
  return {
    error: { code, message: "Unexpected request in batch browser test." },
  };
}

test("batch import detects metadata, applies overrides, tracks per-file progress, retries, survives reload, and links a prefilled ATLAS draft", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const requests: string[] = [];
  page.on("request", (request) => {
    requests.push(request.url());
  });

  const initialItems: SourceBatchItem[] = [
    makeItem(
      "item-1",
      "euler_exam_2026.pdf",
      "Mon examen",
      "turing",
      "exam",
      "restricted",
      "pdf",
      "ready",
      100,
    ),
    makeItem(
      "item-2",
      "ada_td.docx",
      "TD Ada",
      "euler",
      "td",
      "course",
      "docx",
      "converting",
      45,
    ),
    makeItem(
      "item-3",
      "turing_notes.pptx",
      "Turing notes",
      "euler",
      "slides",
      "course",
      "pptx",
      "failed",
      25,
      {
        code: "source.ingestion_failed",
        message: "Docling a échoué sur ce fichier.",
        details: { source_id: "source-item-3", job_id: "job-item-3" },
      },
    ),
    makeItem(
      "item-4",
      "ada_scan.png",
      "Ada scan",
      "euler",
      "notes",
      "course",
      "image",
      "queued",
      0,
    ),
    {
      ...makeItem(
        "item-5",
        "big_scan.pdf",
        "Big scan",
        "euler",
        "slides",
        "course",
        "pdf",
        "failed",
        0,
        {
          code: "source.too_large",
          message: "The file exceeds the 10 MB limit.",
          details: { max_bytes: 10 * 1024 * 1024, filename: "big_scan.pdf" },
        },
      ),
      source_id: null,
      source: null,
      job: null,
      retryable: false,
      sha256: null,
      size_bytes: null,
    },
  ];
  const draftPrompt =
    "Help me study the sources I just imported: TD Ada (EULER); Turing notes (EULER); Ada scan (EULER).";
  const completedItems: SourceBatchItem[] = initialItems.map((item) =>
    item.id === "item-5"
      ? item
      : {
          ...item,
          state: "ready",
          status: "ready",
          progress: 100,
          stage: "done",
          retryable: false,
          error: null,
          job: item.job
            ? {
                ...item.job,
                status: "succeeded",
                progress: 100,
                stage: "done",
                last_error: null,
                finished_at: timestamp,
              }
            : null,
        },
  );
  const completedBatch = makeBatch(completedItems, {
    completed: true,
    status: "completed",
    draftPrompt,
  });

  let batchState: SourceBatch | null = null;
  let capturedBody = "";
  let retried = false;
  let completionServed = false;

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { items: [] } });
      return;
    }
    await route.fulfill({ status: 404, json: errorBody("http.not_found") });
  });

  await page.route(
    /\/api\/sources\/batches(?:\/[^?]*)?(?:\?.*)?$/,
    async (route: Route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.pathname === "/api/sources/batches" && request.method() === "GET") {
        if (retried && !completionServed) {
          completionServed = true;
          batchState = completedBatch;
        }
        await route.fulfill({ json: { items: batchState ? [batchState] : [] } });
        return;
      }
      if (url.pathname === "/api/sources/batches" && request.method() === "POST") {
        capturedBody = request.postDataBuffer()?.toString("utf8") ?? "";
        batchState = makeBatch(initialItems, {
          status: "processing",
          completed: false,
        });
        await route.fulfill({ status: 201, json: batchState });
        return;
      }
      const retryMatch = url.pathname.match(
        /^\/api\/sources\/batches\/([^/]+)\/items\/([^/]+)\/retry$/,
      );
      if (retryMatch && request.method() === "POST") {
        expect(retryMatch[1]).toBe(batchId);
        expect(retryMatch[2]).toBe("item-3");
        retried = true;
        const retryItems: SourceBatchItem[] = initialItems.map((item) =>
          item.id === "item-3"
            ? makeItem(
                "item-3",
                "turing_notes.pptx",
                "Turing notes",
                "euler",
                "slides",
                "course",
                "pptx",
                "queued",
                0,
              )
            : item,
        );
        batchState = makeBatch(retryItems, {
          status: "processing",
          completed: false,
        });
        await route.fulfill({ status: 202, json: batchState });
        return;
      }
      await route.fulfill({ status: 404, json: errorBody("http.not_found") });
    },
  );

  await page.goto("/sources");
  await page.getByTestId("add-sources-button").click();
  await expect(page.getByTestId("add-sources-dialog")).toBeVisible();

  await page.getByTestId("batch-files-input").setInputFiles([
    {
      name: "euler_exam_2026.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 euler exam"),
    },
    {
      name: "ada_td.docx",
      mimeType:
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      buffer: Buffer.from("docx bytes"),
    },
    {
      name: "turing_notes.pptx",
      mimeType:
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      buffer: Buffer.from("pptx bytes"),
    },
    {
      name: "ada_scan.png",
      mimeType: "image/png",
      buffer: Buffer.from("png bytes"),
    },
    {
      name: "big_scan.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 oversized"),
    },
  ]);

  await expect(page.getByTestId("batch-staged-row-0")).toContainText(
    "euler_exam_2026.pdf",
  );
  await expect(page.getByTestId("batch-title-0")).toHaveValue(
    "Euler exam 2026",
  );
  await expect(page.getByTestId("batch-kind-0")).toHaveValue("exam");
  await expect(page.getByTestId("batch-title-1")).toHaveValue("Ada td");
  await expect(page.getByTestId("batch-kind-1")).toHaveValue("td");
  await expect(page.getByTestId("batch-title-2")).toHaveValue("Turing notes");
  await expect(page.getByTestId("batch-kind-2")).toHaveValue("notes");
  await expect(page.getByTestId("batch-title-3")).toHaveValue("Ada scan");
  await expect(page.getByTestId("batch-kind-3")).toHaveValue("notes");
  await expect(page.getByTestId("batch-title-4")).toHaveValue("Big scan");
  await expect(page.getByTestId("batch-kind-4")).toHaveValue("slides");
  await expect(page.getByTestId("batch-course-0")).toHaveValue("ada");
  await expect(page.getByTestId("batch-sensitivity-0")).toHaveValue("course");

  await page.getByTestId("batch-default-course").selectOption("euler");
  await expect(page.getByTestId("batch-course-0")).toHaveValue("euler");
  await expect(page.getByTestId("batch-course-3")).toHaveValue("euler");
  await page.getByTestId("batch-course-0").selectOption("turing");
  await expect(page.getByTestId("batch-course-0")).toHaveValue("turing");
  await expect(page.getByTestId("batch-course-1")).toHaveValue("euler");

  await expect(page.getByTestId("batch-sensitivity-warning")).toHaveCount(0);
  await page.getByTestId("batch-default-sensitivity").selectOption("personal");
  await expect(page.getByTestId("batch-sensitivity-warning")).toContainText(
    "never sent to 9Router",
  );
  await expect(page.getByTestId("batch-sensitivity-0")).toHaveValue("personal");
  await expect(page.getByTestId("batch-sensitivity-3")).toHaveValue("personal");
  await expect(page.getByTestId("batch-sensitivity-4")).toHaveValue("personal");

  await page.getByTestId("batch-sensitivity-1").selectOption("course");
  await page.getByTestId("batch-sensitivity-2").selectOption("course");
  await page.getByTestId("batch-sensitivity-3").selectOption("course");
  await page.getByTestId("batch-sensitivity-4").selectOption("course");
  await page.getByTestId("batch-sensitivity-0").selectOption("restricted");
  await expect(page.getByTestId("batch-sensitivity-0")).toHaveValue(
    "restricted",
  );
  await expect(page.getByTestId("batch-sensitivity-warning")).toBeVisible();

  await page.getByTestId("batch-title-0").fill("Mon examen");
  await page.getByTestId("batch-title-1").fill("TD Ada");
  await page.getByTestId("batch-kind-2").selectOption("slides");

  await page.getByTestId("batch-import-submit").click();

  await expect(page.getByTestId(`batch-${batchId}`)).toBeVisible();
  expect(capturedBody).toMatch(/name="default_course"\r?\n\r?\neuler/);
  expect(capturedBody).toMatch(/name="default_sensitivity"\r?\n\r?\npersonal/);
  expect((capturedBody.match(/name="files"/g) ?? []).length).toBe(5);
  const itemsMatch = capturedBody.match(
    /name="items"\r?\n\r?\n([\s\S]*?)\r?\n--/,
  );
  expect(itemsMatch).not.toBeNull();
  expect(JSON.parse(itemsMatch?.[1] ?? "[]")).toEqual([
    {
      title: "Mon examen",
      course: "turing",
      kind: "exam",
      sensitivity: "restricted",
    },
    { title: "TD Ada", course: "euler", kind: "td", sensitivity: "course" },
    {
      title: "Turing notes",
      course: "euler",
      kind: "slides",
      sensitivity: "course",
    },
    { title: "Ada scan", course: "euler", kind: "notes", sensitivity: "course" },
    {
      title: "Big scan",
      course: "euler",
      kind: "slides",
      sensitivity: "course",
    },
  ]);

  await expect(page.getByTestId("batch-summary-batch-e2e")).toContainText(
    "1 of 5 ready · 2 failed",
  );
  await expect(page.getByTestId("batch-item-state-item-1")).toHaveText("Ready");
  await expect(
    page.getByTestId("batch-item-sensitivity-item-1"),
  ).toHaveText("Restricted");
  await expect(page.getByTestId("batch-item-state-item-2")).toHaveText(
    "Converting",
  );
  await expect(page.getByTestId("batch-item-progress-item-2")).toContainText(
    "45% · Converting with Docling",
  );
  await expect(page.getByTestId("batch-item-state-item-3")).toHaveText(
    "Failed",
  );
  await expect(page.getByTestId("batch-item-error-item-3")).toContainText(
    "Ingestion failed for this file",
  );
  await expect(page.getByTestId("batch-item-state-item-4")).toHaveText(
    "Queued",
  );
  await expect(page.getByTestId("batch-item-state-item-5")).toHaveText(
    "Failed",
  );
  await expect(page.getByTestId("batch-item-error-item-5")).toHaveText(
    "The file exceeds the 10 MB upload limit.",
  );
  await expect(page.getByTestId("batch-item-retry-item-5")).toHaveCount(0);

  // Reloading the page recovers the durable batch and its per-file states.
  await page.reload();
  await page.getByTestId("add-sources-button").click();
  await expect(page.getByTestId(`batch-${batchId}`)).toBeVisible();
  await expect(page.getByTestId("batch-item-state-item-2")).toHaveText(
    "Converting",
  );
  await expect(page.getByTestId("batch-item-state-item-3")).toHaveText(
    "Failed",
  );

  await page.getByTestId("batch-item-retry-item-3").click();
  await expect(page.getByTestId("batch-item-state-item-3")).toHaveText(
    "Queued",
  );
  await expect(page.getByTestId("batch-item-retry-item-3")).toHaveCount(0);

  const askAtlas = page.getByTestId(`batch-ask-atlas-${batchId}`);
  await expect(askAtlas).toBeVisible();
  await expect(page.getByTestId("batch-summary-batch-e2e")).toContainText(
    "4 of 5 ready · 1 failed",
  );
  await expect(page.getByTestId("batch-status-batch-e2e")).toHaveText(
    "Completed",
  );
  await expect(askAtlas).toHaveText("Ask ATLAS about these sources");
  await expect(askAtlas).toHaveAttribute("target", "_blank");
  await expect(askAtlas).toHaveAttribute("rel", "noreferrer");
  const href = await askAtlas.getAttribute("href");
  expect(href).not.toBeNull();
  const deepLink = new URL(href ?? "");
  expect(deepLink.origin).toBe("http://127.0.0.1:18789");
  expect(deepLink.pathname).toBe("/chat/atlas");
  expect(deepLink.searchParams.get("draft")).toBe(draftPrompt);
  expect(deepLink.searchParams.get("draft")).not.toContain("Mon examen");
  expect(page.url()).toMatch(/\/sources$/);
  expect(
    requests.some((url) =>
      /\/api\/chat|\/api\/wiki\/draft|127\.0\.0\.1:18789/.test(url),
    ),
  ).toBe(false);
});

test("batch duplicate hashes offer per-file skip and add-as-new-version choices that persist", async ({
  page,
}) => {
  await signIn(page);
  await useEnglish(page);

  const duplicateOne: SourceBatchDuplicate = {
    existing_source_id: "source-existing-1",
    existing_source_title: "Mon examen",
    existing_source_course: "euler",
    existing_source_version: 2,
    decision: null,
    pending: true,
  };
  const duplicateThree: SourceBatchDuplicate = {
    existing_source_id: "source-existing-3",
    existing_source_title: "Premier jeu",
    existing_source_course: "ada",
    existing_source_version: 1,
    decision: null,
    pending: true,
  };

  const pendingDuplicate = (
    base: SourceBatchItem,
    duplicate: SourceBatchDuplicate,
  ): SourceBatchItem => ({
    ...base,
    state: "duplicate",
    status: "duplicate",
    source_id: null,
    source: null,
    job: null,
    retryable: false,
    duplicate,
  });

  const initialItems: SourceBatchItem[] = [
    pendingDuplicate(
      makeItem(
        "item-1",
        "euler_exam_2026.pdf",
        "Mon examen",
        "euler",
        "exam",
        "course",
        "pdf",
        "queued",
        0,
      ),
      duplicateOne,
    ),
    makeItem(
      "item-2",
      "ada_td.docx",
      "TD Ada",
      "euler",
      "td",
      "course",
      "docx",
      "converting",
      40,
    ),
    pendingDuplicate(
      makeItem(
        "item-3",
        "ada_slides.pptx",
        "Nouveau jeu",
        "euler",
        "td",
        "personal",
        "pptx",
        "queued",
        0,
      ),
      duplicateThree,
    ),
  ];

  let currentItems = initialItems;
  let batchState = makeBatch(currentItems, {
    status: "processing",
    completed: false,
  });
  const decisions: Array<{ itemId: string; decision: string }> = [];

  await page.route(/\/api\/sources(\?.*)?$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({ json: { items: [] } });
      return;
    }
    await route.fulfill({ status: 404, json: errorBody("http.not_found") });
  });

  await page.route(
    /\/api\/sources\/batches(?:\/[^?]*)?(?:\?.*)?$/,
    async (route: Route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (
        url.pathname === "/api/sources/batches" &&
        request.method() === "GET"
      ) {
        await route.fulfill({ json: { items: [batchState] } });
        return;
      }
      const decisionMatch = url.pathname.match(
        /^\/api\/sources\/batches\/([^/]+)\/items\/([^/]+)\/duplicate$/,
      );
      if (decisionMatch && request.method() === "POST") {
        expect(decisionMatch[1]).toBe(batchId);
        const body = request.postDataJSON() as { decision: string };
        decisions.push({ itemId: decisionMatch[2], decision: body.decision });

        if (decisionMatch[2] === "item-1" && body.decision === "skip") {
          currentItems = currentItems.map((item) =>
            item.id === "item-1"
              ? {
                  ...item,
                  state: "skipped",
                  status: "skipped",
                  duplicate: {
                    ...(item.duplicate as SourceBatchDuplicate),
                    decision: "skip",
                    pending: false,
                  },
                }
              : item,
          );
        } else if (
          decisionMatch[2] === "item-3" &&
          body.decision === "add_version"
        ) {
          const queuedVersion = makeItem(
            "item-3",
            "ada_slides.pptx",
            "Nouveau jeu",
            "euler",
            "td",
            "personal",
            "pptx",
            "queued",
            0,
          );
          currentItems = currentItems.map((item) =>
            item.id === "item-3"
              ? {
                  ...queuedVersion,
                  source_id: "source-version-3",
                  duplicate: {
                    ...(item.duplicate as SourceBatchDuplicate),
                    decision: "add_version",
                    pending: false,
                  },
                }
              : item,
          );
        } else {
          await route.fulfill({
            status: 409,
            json: errorBody("source.batch_item_not_duplicate"),
          });
          return;
        }

        batchState = makeBatch(currentItems, {
          status: "processing",
          completed: false,
        });
        await route.fulfill({ status: 202, json: batchState });
        return;
      }
      await route.fulfill({ status: 404, json: errorBody("http.not_found") });
    },
  );

  await page.goto("/sources");
  await page.getByTestId("add-sources-button").click();
  await expect(page.getByTestId("add-sources-dialog")).toBeVisible();

  const duplicateOneRow = page.getByTestId("batch-item-duplicate-item-1");
  await expect(duplicateOneRow).toContainText("Mon examen");
  await expect(duplicateOneRow).toContainText(
    "EULER — Applied Mathematics for AI",
  );
  await expect(duplicateOneRow).toContainText("version 2");
  await expect(page.getByTestId("batch-duplicate-skip-item-1")).toHaveText(
    "Skip",
  );
  await expect(page.getByTestId("batch-duplicate-version-item-1")).toHaveText(
    "Add as new version",
  );
  await expect(duplicateOneRow.getByRole("button")).toHaveCount(2);
  await expect(
    page.getByRole("button", { name: "Add as new version" }),
  ).toHaveCount(2);
  const duplicateThreeRow = page.getByTestId("batch-item-duplicate-item-3");
  await expect(duplicateThreeRow).toContainText("Premier jeu");
  await expect(duplicateThreeRow).toContainText(
    "ADA — Python Programming & Data Structures",
  );
  await expect(duplicateThreeRow).toContainText("version 1");

  await page.getByTestId("batch-duplicate-skip-item-1").click();
  await expect(page.getByTestId("batch-item-state-item-1")).toHaveText(
    "Skipped",
  );
  await expect(
    page.getByTestId("batch-duplicate-decision-item-1"),
  ).toHaveText("Skipped");
  await expect(page.getByTestId("batch-duplicate-skip-item-1")).toHaveCount(0);
  await expect(page.getByTestId("batch-duplicate-version-item-1")).toHaveCount(
    0,
  );
  expect(decisions).toEqual([{ itemId: "item-1", decision: "skip" }]);
  await expect(page.getByTestId("batch-item-state-item-2")).toHaveText(
    "Converting",
  );
  await expect(page.getByTestId("batch-item-progress-item-2")).toContainText(
    "40% · Converting with Docling",
  );
  await expect(page.getByTestId("batch-duplicate-skip-item-3")).toBeVisible();
  await expect(page.getByTestId("batch-duplicate-version-item-3")).toBeVisible();

  await page.reload();
  await page.getByTestId("add-sources-button").click();
  await expect(page.getByTestId(`batch-${batchId}`)).toBeVisible();
  await expect(page.getByTestId("batch-item-state-item-1")).toHaveText(
    "Skipped",
  );
  await expect(
    page.getByTestId("batch-duplicate-decision-item-1"),
  ).toHaveText("Skipped");
  await expect(page.getByTestId("batch-duplicate-skip-item-1")).toHaveCount(0);
  await expect(page.getByTestId("batch-item-state-item-2")).toHaveText(
    "Converting",
  );
  await expect(page.getByTestId("batch-item-duplicate-item-3")).toContainText(
    "Premier jeu",
  );
  await expect(page.getByTestId("batch-duplicate-skip-item-3")).toBeVisible();
  await expect(page.getByTestId("batch-duplicate-version-item-3")).toBeVisible();
  expect(decisions).toHaveLength(1);

  await page.getByTestId("batch-duplicate-version-item-3").click();
  await expect(page.getByTestId("batch-item-state-item-3")).toHaveText(
    "Queued",
  );
  await expect(
    page.getByTestId("batch-duplicate-decision-item-3"),
  ).toHaveText("Added as new version");
  await expect(
    page.getByTestId("batch-item-item-3").getByRole("link", { name: "Open" }),
  ).toHaveAttribute("href", "/sources/source-version-3");
  await expect(page.getByTestId("batch-duplicate-version-item-3")).toHaveCount(
    0,
  );
  await expect(page.getByTestId("batch-item-state-item-1")).toHaveText(
    "Skipped",
  );
  await expect(page.getByTestId("batch-item-state-item-2")).toHaveText(
    "Converting",
  );
  expect(decisions).toEqual([
    { itemId: "item-1", decision: "skip" },
    { itemId: "item-3", decision: "add_version" },
  ]);

  await page.reload();
  await page.getByTestId("add-sources-button").click();
  await expect(page.getByTestId(`batch-${batchId}`)).toBeVisible();
  await expect(page.getByTestId("batch-item-state-item-3")).toHaveText(
    "Queued",
  );
  await expect(
    page.getByTestId("batch-duplicate-decision-item-3"),
  ).toHaveText("Added as new version");
  await expect(page.getByTestId("batch-item-state-item-1")).toHaveText(
    "Skipped",
  );
  expect(decisions).toHaveLength(2);
});
