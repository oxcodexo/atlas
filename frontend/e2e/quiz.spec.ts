import { expect, test } from "@playwright/test";

const password = process.env.ATLAS_E2E_PASSWORD ?? "atlas-e2e-password";

const citation = {
  source_id: "quiz-e2e-source",
  page: 1,
  quote: "Une fonction récursive s'appelle elle-même.",
  bbox: [0, 0, 1, 1],
  resolved: true,
  issues: [],
  citation_anchor: "/sources/quiz-e2e-source?page=1&bbox=0,0,1,1",
  citation_url:
    "http://127.0.0.1:8010/sources/quiz-e2e-source?page=1&bbox=0,0,1,1",
  source: {
    id: "quiz-e2e-source",
    course: "ada",
    kind: "slides",
    title: "ADA slides",
    filename: "ada.pdf",
    version: 1,
    status: "ready",
  },
  source_page_id: null,
};

const items = Array.from({ length: 5 }, (_, index) => ({
  id: `item-${index + 1}`,
  position: index + 1,
  mode: "multiple_choice",
  prompt: `Question ${index + 1}: what does a recursive function do?`,
  choices: [
    { id: "A", text: "It calls itself" },
    { id: "B", text: "It stops immediately" },
  ],
  answer_key: {},
  rationale: "",
  difficulty: "medium",
  concept_ids: ["ada.concept.recursion"],
  status: "approved",
  ai_generated: true,
  citations: [citation],
  created_at: "2026-12-12T10:00:00Z",
  updated_at: "2026-12-12T10:00:00Z",
}));

const quiz = {
  id: "quiz-e2e-1",
  course: "ada",
  title: "Recursion practice",
  mode: "multiple_choice",
  status: "approved",
  tier: "normal",
  difficulty: "mixed",
  language: "en",
  language_source: "ui",
  ai_generated: true,
  origin: "official",
  concept_ids: ["ada.concept.recursion"],
  item_count: 5,
  citation_count: 5,
  provenance: {
    model: "openai/gpt-4o-mini",
    requested_at: "2026-12-12T09:59:00Z",
    generated_at: "2026-12-12T10:00:00Z",
    attempts: 1,
    evidence_count: 5,
    wiki_page_ids: [],
  },
  error: null,
  created_by: "student",
  created_at: "2026-12-12T10:00:00Z",
  updated_at: "2026-12-12T10:00:00Z",
  items,
  error_detail: null,
};

function makeAttempt(
  selected: Record<string, string>,
  id: string,
  submittedAt: string,
) {
  const answers = items.map((item, index) => {
    const choiceId = selected[item.id] ?? "B";
    const correct = choiceId === "A";
    const chosen = item.choices.find((choice) => choice.id === choiceId);
    return {
      item_id: item.id,
      position: index + 1,
      mode: "multiple_choice",
      prompt: item.prompt,
      difficulty: "medium",
      concept_ids: item.concept_ids,
      response: { choice_id: choiceId, choice_text: chosen?.text ?? "" },
      answer_key: { choice_id: "A", choice_text: "It calls itself" },
      is_correct: correct,
      score: correct ? 1 : 0,
      rationale: "A recursive function calls itself on a smaller input.",
      citations: [citation],
    };
  });
  const correctCount = answers.filter((answer) => answer.is_correct).length;
  return {
    id,
    quiz_id: quiz.id,
    course: "ada",
    quiz_title: quiz.title,
    mode: "multiple_choice",
    score: correctCount / items.length,
    correct_count: correctCount,
    item_count: items.length,
    duration_seconds: 12,
    item_ids: items.map((item) => item.id),
    concept_ids: ["ada.concept.recursion"],
    answers,
    ai_generated: true,
    origin: "official",
    tier: "normal",
    difficulty: "mixed",
    quiz_provenance: quiz.provenance,
    created_by: "student",
    submitted_at: submittedAt,
    created_at: submittedAt,
  };
}

test("student starts and submits a five-question quiz", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("student");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:8010/");

  await page.goto("/settings");
  const english = page.locator('input[name="language"][value="en"]');
  if (!(await english.isChecked())) {
    await english.click();
    await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  }

  const historical = makeAttempt({}, "attempt-e2e-1", "2026-12-11T10:00:00Z");
  type SubmissionBody = {
    answers: { item_id: string; choice_id?: string }[];
    duration_seconds: number;
  };
  let submittedAttempt: ReturnType<typeof makeAttempt> | null = null;
  let submittedBody: SubmissionBody | null = null;

  await page.route(/\/api\/quizzes\/quiz-e2e-1$/, async (route) => {
    await route.fulfill({ json: { quiz } });
  });
  await page.route(/\/api\/quizzes\/quiz-e2e-1\/attempts$/, async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: {
          items: submittedAttempt ? [submittedAttempt, historical] : [historical],
        },
      });
      return;
    }
    submittedBody = route.request().postDataJSON();
    const selected = Object.fromEntries(
      (submittedBody?.answers ?? []).map((answer) => [
        answer.item_id,
        answer.choice_id ?? "",
      ]),
    );
    submittedAttempt = makeAttempt(
      selected,
      "attempt-e2e-2",
      "2026-12-12T10:05:00Z",
    );
    await route.fulfill({ status: 201, json: { attempt: submittedAttempt } });
  });

  await page.goto("/quizzes/quiz-e2e-1");
  await expect(
    page.getByRole("heading", { name: "Recursion practice" }),
  ).toBeVisible();
  await expect(page.getByTestId("quiz-provenance")).toContainText(
    "openai/gpt-4o-mini",
  );
  await expect(page.getByText("AI generated").first()).toBeVisible();
  await expect(page.getByTestId("quiz-attempt-history")).toContainText("0%");

  await page.getByTestId("quiz-start").click();
  await expect(page.getByTestId("quiz-runner")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Recursion practice" }),
  ).toBeVisible();
  await expect(page.getByTestId("quiz-provenance")).toContainText(
    "openai/gpt-4o-mini",
  );
  await expect(page.getByText("AI generated").first()).toBeVisible();

  const submit = page.getByTestId("quiz-submit-attempt");
  await expect(submit).toBeDisabled();
  for (const item of items.slice(0, 4)) {
    await page.locator(`input[name="${item.id}"][value="A"]`).check();
  }
  await page.locator('input[name="item-5"][value="B"]').check();
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(page.getByTestId("quiz-attempt-result")).toBeVisible();
  await expect(page.getByTestId("quiz-attempt-result")).toContainText("80%");
  await expect(page.getByTestId("quiz-attempt-result")).toContainText(
    "4 of 5 correct",
  );
  await expect(page.getByTestId("quiz-feedback-item-1")).toContainText(
    "Correct",
  );
  await expect(page.getByTestId("quiz-feedback-item-5")).toContainText(
    "Incorrect",
  );
  await expect(page.getByTestId("quiz-attempt-result")).toContainText(
    "A recursive function calls itself on a smaller input.",
  );
  await expect(page.getByTestId("quiz-attempt-result")).toContainText(
    "Une fonction récursive s'appelle elle-même.",
  );
  await expect(page.getByTestId("quiz-attempt-history")).toContainText("80%");
  await expect(page.getByTestId("quiz-attempt-history")).toContainText("Latest");

  const body = submittedBody as SubmissionBody | null;
  expect(body?.answers).toHaveLength(5);
  expect(body?.answers.map((answer) => answer.item_id)).toEqual(
    items.map((item) => item.id),
  );
  expect(body?.duration_seconds).toBeGreaterThanOrEqual(0);
});
