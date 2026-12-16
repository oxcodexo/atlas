import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const functions = {
  concept_id: "ada.concept.functions",
  label: "Functions",
  course: "ada",
  alpha: 3.5,
  beta: 2,
  mastery: 0.8,
  confidence: 0.55,
  band: "strong",
  last_evidence_at: "2026-12-10T10:00:00Z",
  attempt_count: 2,
};

const recursion = {
  concept_id: "ada.concept.recursion",
  label: "Recursion",
  course: "ada",
  alpha: 2.5,
  beta: 3,
  mastery: 0.45,
  confidence: 0.35,
  band: "developing",
  last_evidence_at: "2026-12-12T10:00:00Z",
  attempt_count: 1,
};

const matrices = {
  concept_id: "euler.concept.matrices",
  label: "Matrices",
  course: "euler",
  alpha: 2,
  beta: 4.5,
  mastery: 0.3,
  confidence: 0.4,
  band: "weak",
  last_evidence_at: "2026-12-12T09:00:00Z",
  attempt_count: 1,
};

const attempt = {
  id: "attempt-progress-1",
  quiz_id: "quiz-progress-1",
  quiz_title: "Recursion practice",
  course: "ada",
  score: 0.5,
  correct_count: 1,
  item_count: 2,
  duration_seconds: 65,
  concept_ids: ["ada.concept.recursion"],
  band: "developing",
  submitted_at: "2026-12-12T10:00:00Z",
};

const overview = {
  course: null,
  bands: { weak: 0.4, strong: 0.7 },
  concepts: [
    { ...recursion, prerequisites: [functions] },
    { ...functions, prerequisites: [] },
    { ...matrices, prerequisites: [] },
  ],
  weak_concepts: [{ ...matrices, prerequisites: [] }],
  recent_attempts: [attempt],
  suggested_next: { ...matrices, prerequisites: [], reason: "weak" },
};

const detail = {
  ...recursion,
  prerequisites: [functions],
  prerequisite_of: [],
  supporting_attempts: [
    {
      ...attempt,
      items: [
        {
          item_id: "item-1",
          prompt: "What does a recursive function do?",
          difficulty: "medium",
          is_correct: true,
          score: 1,
          concept_ids: ["ada.concept.recursion"],
        },
      ],
    },
  ],
};

test("student reads the mastery heatmap and concept prerequisites", async ({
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

  const requestedCourses: (string | null)[] = [];
  await page.route(/\/api\/progress.*/, async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith("/api/progress/concepts/")) {
      await route.fulfill({ json: { concept: detail } });
      return;
    }
    requestedCourses.push(url.searchParams.get("course"));
    const course = url.searchParams.get("course");
    if (course === "euler") {
      await route.fulfill({
        json: {
          ...overview,
          course: "euler",
          concepts: overview.concepts.filter(
            (concept) => concept.course === "euler",
          ),
          weak_concepts: overview.weak_concepts,
          recent_attempts: overview.recent_attempts.filter(
            (item) => item.course === "euler",
          ),
          suggested_next: overview.suggested_next,
        },
      });
      return;
    }
    await route.fulfill({ json: overview });
  });

  await page.getByRole("link", { name: "Progress" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/progress");
  await expect(
    page.getByRole("heading", { name: "Progress", exact: true }),
  ).toBeVisible();

  await expect(page.getByTestId("progress-suggested")).toContainText(
    "Matrices",
  );
  await expect(page.getByTestId("progress-suggested")).toContainText(
    "weak right now",
  );
  await expect(page.getByTestId("progress-suggested")).toContainText("30%");

  await expect(page.getByTestId("progress-heatmap")).toContainText("Recursion");
  await expect(page.getByTestId("progress-heatmap")).toContainText("45%");
  await expect(page.getByTestId("progress-weak")).toContainText("Matrices");

  await expect(page.getByTestId("progress-recent")).toContainText(
    "Recursion practice",
  );
  await expect(page.getByTestId("progress-recent")).toContainText("50%");

  await page.getByTestId("progress-course-filter").selectOption("euler");
  await expect
    .poll(() => requestedCourses.includes("euler"))
    .toBe(true);
  await expect(page.getByTestId("progress-heatmap")).not.toContainText(
    "Recursion",
  );
  await expect(page.getByTestId("progress-heatmap")).toContainText("Matrices");

  await page.getByTestId("progress-course-filter").selectOption("all");
  await expect(page.getByTestId("progress-heatmap")).toContainText("Recursion");
  await page
    .getByTestId("progress-concept-ada.concept.recursion")
    .click();
  await expect(page).toHaveURL(
    "http://127.0.0.1:8010/progress/concepts/ada.concept.recursion",
  );
  await expect(
    page.getByRole("heading", { name: "Recursion", exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId("progress-detail-stats")).toContainText("45%");
  await expect(page.getByTestId("progress-detail-stats")).toContainText("35%");
  await expect(page.getByTestId("progress-prerequisites")).toContainText(
    "Functions",
  );
  await expect(page.getByTestId("progress-prerequisites")).toContainText(
    "Mastery is not propagated along these edges.",
  );
  await expect(page.getByTestId("progress-supporting")).toContainText(
    "What does a recursive function do?",
  );
  await expect(page.getByTestId("progress-supporting")).toContainText(
    "Correct",
  );
});
