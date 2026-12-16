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
  await expect(page).toHaveURL("http://127.0.0.1:8010/wiki");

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

test("student writes a short answer and sees rubric feedback pending review", async ({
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

  const shortItem = {
    id: "short-item-1",
    position: 1,
    mode: "short_answer",
    prompt: "Explain how a recursive function stops.",
    choices: [],
    answer_key: {},
    rationale: "",
    difficulty: "medium",
    concept_ids: ["ada.concept.recursion"],
    status: "approved",
    ai_generated: true,
    citations: [citation],
    created_at: "2026-12-12T10:00:00Z",
    updated_at: "2026-12-12T10:00:00Z",
  };
  const shortQuiz = {
    ...quiz,
    id: "quiz-e2e-short",
    mode: "short_answer",
    item_count: 1,
    citation_count: 1,
    items: [shortItem],
  };
  const rubric = [
    {
      id: "C1",
      criterion: "Recursion definition",
      description: "Explains that a recursive function calls itself.",
      weight: 1,
    },
    {
      id: "C2",
      criterion: "Base case",
      description: "Explains that a base case stops the recursion.",
      weight: 1,
    },
  ];
  const shortAttempt = {
    id: "attempt-e2e-short",
    quiz_id: shortQuiz.id,
    course: "ada",
    quiz_title: shortQuiz.title,
    mode: "short_answer",
    score: 0.5,
    correct_count: 0,
    item_count: 1,
    duration_seconds: 20,
    item_ids: [shortItem.id],
    concept_ids: ["ada.concept.recursion"],
    answers: [
      {
        item_id: shortItem.id,
        position: 1,
        mode: "short_answer",
        prompt: shortItem.prompt,
        difficulty: "medium",
        concept_ids: ["ada.concept.recursion"],
        response: { value: "It calls itself until a base case." },
        answer_key: {
          reference_answer:
            "A recursive function calls itself until it reaches a base case.",
          rubric,
        },
        is_correct: true,
        score: 0.5,
        rationale: "The cited source defines recursion.",
        citations: [citation],
        judge: {
          model: "openai/gpt-4o-mini",
          language: "en",
          score: 0.5,
          confidence: 0.2,
          threshold: 0.7,
          high_confidence: false,
          feedback: "The answer is incomplete and needs more detail.",
          criteria: rubric.map((criterion) => ({
            ...criterion,
            criterion_id: criterion.id,
            points: 0.5,
            feedback: "The criterion is only partly met.",
            evidence_ids: ["E1"],
            citations: [citation],
          })),
          review_status: "pending",
        },
      },
    ],
    ai_generated: true,
    origin: "official",
    tier: "normal",
    difficulty: "mixed",
    quiz_provenance: shortQuiz.provenance,
    created_by: "student",
    submitted_at: "2026-12-12T10:05:00Z",
    created_at: "2026-12-12T10:05:00Z",
  };
  let submittedValue: string | null = null;

  await page.route(/\/api\/quizzes\/quiz-e2e-short$/, async (route) => {
    await route.fulfill({ json: { quiz: shortQuiz } });
  });
  await page.route(
    /\/api\/quizzes\/quiz-e2e-short\/attempts$/,
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: { items: [] } });
        return;
      }
      const body = route.request().postDataJSON() as {
        answers: { item_id: string; value?: string }[];
      };
      submittedValue = body.answers[0]?.value ?? null;
      await route.fulfill({ status: 201, json: { attempt: shortAttempt } });
    },
  );

  await page.goto("/quizzes/quiz-e2e-short");
  await expect(
    page.getByRole("heading", { name: "Recursion practice" }),
  ).toBeVisible();
  await page.getByTestId("quiz-start").click();
  await page
    .getByLabel("Your written answer")
    .fill("It calls itself until a base case.");
  await page.getByTestId("quiz-submit-attempt").click();

  await expect(page.getByTestId("quiz-attempt-result")).toBeVisible();
  await expect(page.getByTestId("quiz-judge-short-item-1")).toContainText(
    "Rubric feedback",
  );
  await expect(page.getByTestId("quiz-judge-short-item-1")).toContainText(
    "Recursion definition",
  );
  await expect(page.getByTestId("quiz-judge-short-item-1")).toContainText(
    "The criterion is only partly met.",
  );
  await expect(page.getByTestId("quiz-judge-short-item-1")).toContainText(
    "Pending review",
  );
  await expect(
    page.getByTestId("quiz-judge-review-pending-short-item-1"),
  ).toContainText("This grade is provisional");
  await expect(page.getByTestId("quiz-attempt-result")).toContainText(
    "A recursive function calls itself until it reaches a base case.",
  );
  expect(submittedValue).toBe("It calls itself until a base case.");
});

test("student edits starter code and sees sanitized sandbox feedback", async ({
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

  const starter =
    "def recursive_sum(n: int) -> int:\n" +
    '    """Return 1 + 2 + ... + n using recursion."""\n' +
    "    raise NotImplementedError\n";
  const solution =
    "def recursive_sum(n: int) -> int:\n" +
    "    if n == 0:\n" +
    "        return 0\n" +
    "    return n + recursive_sum(n - 1)\n";
  const codeItem = {
    id: "code-item-1",
    position: 1,
    mode: "code",
    prompt: "Implement recursive_sum(n) to return 1 + 2 + ... + n.",
    choices: [],
    answer_key: {},
    starter_code: starter,
    rationale: "The base case returns zero.",
    difficulty: "easy",
    concept_ids: ["ada.concept.recursion"],
    status: "approved",
    ai_generated: false,
    citations: [],
    created_at: "2026-12-13T10:00:00Z",
    updated_at: "2026-12-13T10:00:00Z",
  };
  const codeQuiz = {
    ...quiz,
    id: "quiz-e2e-code",
    title: "ADA code practice",
    mode: "code",
    item_count: 1,
    citation_count: 0,
    ai_generated: false,
    provenance: {
      model: null,
      generated_at: "2026-12-13T10:00:00Z",
      evidence_count: 0,
      exercise_ids: ["ada.recursive-sum"],
    },
    items: [codeItem],
  };
  const codeAttempt = {
    id: "attempt-e2e-code",
    quiz_id: codeQuiz.id,
    course: "ada",
    quiz_title: codeQuiz.title,
    mode: "code",
    score: 1,
    correct_count: 1,
    item_count: 1,
    duration_seconds: 15,
    item_ids: [codeItem.id],
    concept_ids: ["ada.concept.recursion"],
    answers: [
      {
        item_id: codeItem.id,
        position: 1,
        mode: "code",
        prompt: codeItem.prompt,
        difficulty: "easy",
        concept_ids: ["ada.concept.recursion"],
        response: { value: solution },
        answer_key: {
          exercise_id: "ada.recursive-sum",
          function_name: "recursive_sum",
        },
        is_correct: true,
        score: 1,
        rationale: codeItem.rationale,
        citations: [],
        sandbox: {
          status: "passed",
          feedback: "All 3 hidden tests passed.",
          tests_passed: 3,
          tests_failed: 0,
          duration_ms: 40,
        },
      },
    ],
    ai_generated: false,
    origin: "official",
    tier: "normal",
    difficulty: "easy",
    quiz_provenance: codeQuiz.provenance,
    created_by: "student",
    submitted_at: "2026-12-13T10:05:00Z",
    created_at: "2026-12-13T10:05:00Z",
  };
  let submittedCode: string | null = null;

  await page.route(/\/api\/quizzes\/quiz-e2e-code$/, async (route) => {
    await route.fulfill({ json: { quiz: codeQuiz } });
  });
  await page.route(
    /\/api\/quizzes\/quiz-e2e-code\/attempts$/,
    async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({ json: { items: [] } });
        return;
      }
      const body = route.request().postDataJSON() as {
        answers: { item_id: string; value?: string }[];
      };
      submittedCode = body.answers[0]?.value ?? null;
      await route.fulfill({ status: 201, json: { attempt: codeAttempt } });
    },
  );

  await page.goto("/quizzes/quiz-e2e-code");
  await expect(
    page.getByRole("heading", { name: "ADA code practice" }),
  ).toBeVisible();
  await page.getByTestId("quiz-start").click();

  const editor = page.getByTestId("quiz-code-code-item-1");
  await expect(editor).toHaveValue(starter);
  await editor.fill(solution);
  await page.getByTestId("quiz-submit-attempt").click();

  await expect(page.getByTestId("quiz-attempt-result")).toBeVisible();
  await expect(
    page.getByTestId("quiz-code-feedback-code-item-1"),
  ).toContainText("Passed");
  await expect(
    page.getByTestId("quiz-code-feedback-code-item-1"),
  ).toContainText("All 3 hidden tests passed.");
  await expect(
    page.getByTestId("quiz-code-feedback-code-item-1"),
  ).toContainText(solution);
  expect(submittedCode).toBe(solution);
});
