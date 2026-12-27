import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

test("seeded draft shows a diff and can be approved end to end", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }

  await page.goto("/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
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
  await expect(page.getByTestId("review-detail")).toContainText("Submitted");

  await page.setViewportSize({ width: 390, height: 844 });
  const diff = page.getByTestId("review-diff");
  await expect(diff).toBeVisible();
  const pageMetrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(pageMetrics.scrollWidth).toBeLessThanOrEqual(pageMetrics.clientWidth);
  const diffMetrics = await diff.evaluate((element) => ({
    scrollWidth: element.scrollWidth,
    clientWidth: element.clientWidth,
  }));
  expect(diffMetrics.scrollWidth).toBeLessThanOrEqual(diffMetrics.clientWidth);

  await page.getByTestId("review-reason").fill("Verified in the demo.");
  await page.getByTestId("review-approve").click();
  await expect(page.getByTestId("review-notice")).toContainText("Approved");

  await page.goto("/wiki/ada.note.review-queue-demo");
  await expect(page.getByTestId("wiki-page-title")).toHaveText(
    "Review queue demo",
  );
  await expect(page.getByTestId("wiki-status")).toHaveText("Approved");
  await expect(page.getByTestId("wiki-readonly")).toBeVisible();
});

test("requests changes with a reason from Approvals", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

  await page.goto("/system/approvals");
  await expect(
    page.getByRole("heading", { name: "Approvals", exact: true }),
  ).toBeVisible();

  await page.getByTestId("review-seed").click();
  await expect(page.getByTestId("review-notice")).toContainText(
    "Demo draft added",
  );

  await page.getByTestId("review-request-changes").click();
  await expect(page.getByTestId("review-detail")).toContainText(
    "A reason is required",
  );
  const reason = page.getByTestId("review-reason");
  const error = page.getByTestId("review-action-error");
  await expect(error).toHaveAttribute("role", "alert");
  await expect(reason).toBeFocused();
  await expect(reason).toHaveAttribute("aria-invalid", "true");
  await expect(reason).toHaveAttribute("aria-describedby", "review-action-error");

  await reason.fill("Add a worked example.");
  await expect(error).toHaveCount(0);
  await expect(reason).not.toHaveAttribute("aria-invalid", "true");
  await page.getByTestId("review-request-changes").click();
  await expect(page.getByTestId("review-notice")).toContainText(
    "Changes requested",
  );
});

test("reviewer inspects and approves a low-confidence short-answer grade", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }

  const longToken = "unbroken".repeat(18);
  const citation = {
    source_id: "review-e2e-source",
    page: 1,
    quote: `Une fonction récursive s'appelle elle-même. https://example.invalid/${longToken}`,
    bbox: [0, 0, 1, 1],
    resolved: true,
    issues: [],
    citation_anchor: "/sources/review-e2e-source?page=1&bbox=0,0,1,1",
    citation_url:
      "http://127.0.0.1:8010/sources/review-e2e-source?page=1&bbox=0,0,1,1",
    source: {
      id: "review-e2e-source",
      course: "ada",
      kind: "slides",
      title: `ADA slides ${longToken}`,
      filename: "ada.pdf",
      version: 1,
      status: "ready",
    },
    source_page_id: null,
  };
  const rubric = [
    {
      id: "C1",
      criterion: `Recursion definition ${longToken}`,
      description: "Explains that a recursive function calls itself.",
      weight: 1,
    },
  ];
  const proposal = {
    course: "ada",
    quiz_id: "quiz-review-e2e",
    quiz_title: "Recursion practice",
    attempt_id: "attempt-review-e2e",
    item_id: "short-item-1",
    position: 1,
    prompt: "Explain how a recursive function stops.",
    answer: "It calls itself.",
    reference_answer:
      "A recursive function calls itself until it reaches a base case.",
    rubric,
    difficulty: "medium",
    concept_ids: ["ada.concept.recursion"],
    language: "en",
    model: "openai/gpt-4o-mini",
    score: 0.4,
    confidence: 0.2,
    threshold: 0.7,
    feedback: `The answer is incomplete and needs more detail. ${longToken}`,
    criteria: rubric.map((criterion) => ({
      ...criterion,
      criterion_id: criterion.id,
      points: 0.4,
      feedback: `The criterion is only partly met. ${longToken}`,
      evidence_ids: ["E1"],
      citations: [citation],
    })),
    citations: [citation],
  };
  const summary = {
    id: "review-short-1",
    kind: "short_answer_grade",
    target_id: "attempt-review-e2e:short-item-1",
    course: "ada",
    tier: "normal",
    status: "pending",
    title: `Recursion practice ${longToken} — Q1 short answer`,
    requester: `student-${longToken}`,
    assignee: null,
    decision: null,
    decided_by: null,
    decided_at: null,
    reason: "The judge was not confident enough to update mastery automatically.",
    created_at: "2026-12-13T10:00:00Z",
    updated_at: "2026-12-13T10:00:00Z",
    proposal,
  };
  const detail = {
    ...summary,
    current: null,
    proposed: { title: summary.title, ...proposal },
    diff: [],
    evidence: {
      required: false,
      satisfied: true,
      requires_official: false,
      official_external: 1,
      resolved: 1,
      clean: 1,
      broken: 0,
      total: 1,
      block_reason: null,
      block_message: null,
      sources: [
        {
          source_id: citation.source_id,
          page: 1,
          resolved: true,
          kind: "slides",
          title: "ADA slides",
          citation_anchor: citation.citation_anchor,
        },
      ],
    },
    audit: [],
    commit: null,
  };
  let decided = false;

  await page.route(/\/api\/review\/items(\?.*)?$/, async (route) => {
    await route.fulfill({
      json: { items: [decided ? { ...summary, status: "approved" } : summary] },
    });
  });
  await page.route(/\/api\/review\/items\/review-short-1$/, async (route) => {
    await route.fulfill({
      json: {
        item: decided
          ? {
              ...detail,
              status: "approved",
              decision: "approved",
              decided_by: "student",
              decided_at: "2026-12-13T10:05:00Z",
            }
          : detail,
      },
    });
  });
  await page.route(
    /\/api\/review\/items\/review-short-1\/decide$/,
    async (route) => {
      decided = true;
      await route.fulfill({
        json: {
          item: {
            ...detail,
            status: "approved",
            decision: "approved",
            decided_by: "student",
            decided_at: "2026-12-13T10:05:00Z",
          },
        },
      });
    },
  );

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/review");
  const shortAnswer = page.getByTestId("review-short-answer");
  await expect(shortAnswer).toBeVisible();
  await expect(shortAnswer).toContainText(
    "Explain how a recursive function stops.",
  );
  await expect(shortAnswer).toContainText("It calls itself.");
  await expect(shortAnswer).toContainText(
    "A recursive function calls itself until it reaches a base case.",
  );
  await expect(shortAnswer).toContainText(
    "The answer is incomplete and needs more detail.",
  );
  await expect(shortAnswer).toContainText("Recursion definition");
  await expect(shortAnswer).toContainText("Judge confidence");
  await expect(shortAnswer).toContainText("Mastery stays unchanged");
  const pageMetrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(pageMetrics.scrollWidth).toBeLessThanOrEqual(pageMetrics.clientWidth);
  const overflowing = await page.evaluate(() => {
    const root = document.querySelector('[data-testid="review-page"]');
    if (!root) {
      return ["missing review page"];
    }
    return Array.from(root.querySelectorAll("*"))
      .filter((element) => {
        const style = getComputedStyle(element);
        return (
          element.clientWidth > 0 &&
          element.scrollWidth > element.clientWidth + 1 &&
          style.overflowX === "visible"
        );
      })
      .map((element) => `${element.tagName}.${element.className}`);
  });
  expect(overflowing).toEqual([]);

  await page.getByTestId("review-approve").click();
  await expect(page.getByTestId("review-notice")).toContainText("Approved");
  await expect(page.getByTestId("review-short-answer")).toContainText(
    "now counts toward the student's mastery",
  );
});
