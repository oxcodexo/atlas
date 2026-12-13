import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  submitQuizAttempt,
  type Quiz,
  type QuizAttempt,
} from "../api";
import { translateApiError } from "../errors";
import { formatDuration, formatNumber } from "../format";
import { QuizItemBadges } from "./QuizCitations";

export function QuizRunner({
  quiz,
  onSubmitted,
}: {
  quiz: Quiz;
  onSubmitted: (attempt: QuizAttempt) => void;
}) {
  const { t, i18n } = useTranslation();
  const [answers, setAnswers] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      quiz.items
        .filter((item) => item.mode === "code")
        .map((item) => [item.id, item.starter_code ?? ""]),
    ),
  );
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const answeredCount = quiz.items.filter((item) =>
    Boolean(answers[item.id]?.trim()),
  ).length;
  const missingCount = quiz.items.length - answeredCount;

  useEffect(() => {
    if (startedAt === null) {
      return;
    }
    const update = () => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    };
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [startedAt]);

  function setAnswer(itemId: string, value: string) {
    setAnswers((current) => ({ ...current, [itemId]: value }));
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (startedAt === null) {
      return;
    }
    if (missingCount > 0) {
      return;
    }
    const duration = Math.max(
      0,
      Math.floor((Date.now() - startedAt) / 1000),
    );
    const payload = quiz.items.map((item) =>
      item.mode === "multiple_choice"
        ? { item_id: item.id, choice_id: answers[item.id] }
        : item.mode === "code"
          ? {
              item_id: item.id,
              value: answers[item.id] ?? item.starter_code ?? "",
            }
          : { item_id: item.id, value: answers[item.id].trim() },
    );
    setSubmitting(true);
    setError(null);
    try {
      const body = await submitQuizAttempt(quiz.id, {
        answers: payload,
        duration_seconds: duration,
      });
      onSubmitted(body.attempt);
    } catch (caught) {
      setError(translateApiError(caught, t, "quizzes.attempt.submitFailed"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      {startedAt === null ? (
        <article className="panel" data-testid="quiz-runner-start">
          <h2>{t("quizzes.attempt.takeTitle")}</h2>
          <p className="muted">{t("quizzes.attempt.takeLead")}</p>
          <div className="quiz-runner-actions">
            <button
              type="button"
              className="primary"
              data-testid="quiz-start"
              onClick={() => setStartedAt(Date.now())}
            >
              {t("quizzes.attempt.start")}
            </button>
          </div>
        </article>
      ) : (
        <form
          className="quiz-runner"
          onSubmit={(event) => void handleSubmit(event)}
          data-testid="quiz-runner"
        >
          <article className="panel quiz-runner-bar">
            <div>
              <h2>{t("quizzes.attempt.takeTitle")}</h2>
              <p className="muted">{t("quizzes.attempt.takeLead")}</p>
            </div>
            <div className="quiz-runner-status">
              <span className="badge neutral">
                {t("quizzes.attempt.answered", {
                  answered: formatNumber(answeredCount, i18n.language),
                  total: formatNumber(quiz.items.length, i18n.language),
                })}
              </span>
              <span className="badge neutral">
                {t("quizzes.attempt.elapsed", {
                  duration: formatDuration(elapsedSeconds),
                })}
              </span>
            </div>
          </article>

          <ol className="quiz-items">
            {quiz.items.map((item) => (
              <li className="panel quiz-item" key={item.id}>
                <div className="wiki-result-heading">
                  <h2>
                    {t("quizzes.detail.question", {
                      number: item.position,
                    })}
                  </h2>
                  <QuizItemBadges item={item} />
                </div>

                <p className="quiz-prompt">{item.prompt}</p>

                {item.mode === "multiple_choice" ? (
                  <fieldset className="quiz-answer-options">
                    <legend>{t("quizzes.attempt.chooseOne")}</legend>
                    {item.choices.map((choice) => (
                      <label
                        key={choice.id}
                        className={`quiz-choice quiz-answer-choice${
                          answers[item.id] === choice.id ? " selected" : ""
                        }`}
                      >
                        <input
                          type="radio"
                          name={item.id}
                          value={choice.id}
                          checked={answers[item.id] === choice.id}
                          onChange={() => setAnswer(item.id, choice.id)}
                        />
                        <span className="quiz-choice-id">{choice.id}</span>
                        <span>{choice.text}</span>
                      </label>
                    ))}
                  </fieldset>
                ) : item.mode === "numeric" ? (
                  <label className="quiz-numeric-input">
                    {t("quizzes.attempt.numericLabel")}
                    <input
                      type="text"
                      inputMode="decimal"
                      value={answers[item.id] ?? ""}
                      placeholder={t("quizzes.attempt.numericPlaceholder")}
                      onChange={(event) =>
                        setAnswer(item.id, event.target.value)
                      }
                    />
                  </label>
                ) : item.mode === "code" ? (
                  <label className="quiz-code-input">
                    <span>{t("quizzes.attempt.codeLabel")}</span>
                    <textarea
                      rows={14}
                      spellCheck={false}
                      autoCapitalize="off"
                      autoCorrect="off"
                      data-testid={`quiz-code-${item.id}`}
                      value={answers[item.id] ?? item.starter_code ?? ""}
                      placeholder={t("quizzes.attempt.codePlaceholder")}
                      onChange={(event) =>
                        setAnswer(item.id, event.target.value)
                      }
                    />
                    <span className="muted quiz-field-hint">
                      {t("quizzes.attempt.codeHint")}
                    </span>
                  </label>
                ) : (
                  <label className="quiz-short-answer-input">
                    {t("quizzes.attempt.shortAnswerLabel")}
                    <textarea
                      rows={6}
                      value={answers[item.id] ?? ""}
                      placeholder={t("quizzes.attempt.shortAnswerPlaceholder")}
                      onChange={(event) =>
                        setAnswer(item.id, event.target.value)
                      }
                    />
                  </label>
                )}
              </li>
            ))}
          </ol>

          {error ? <p className="form-error">{error}</p> : null}
          {missingCount > 0 ? (
            <p className="muted" data-testid="quiz-runner-missing">
              {t("quizzes.attempt.answerAll")}
            </p>
          ) : null}
          <div className="quiz-runner-actions">
            <button
              type="submit"
              className="primary"
              data-testid="quiz-submit-attempt"
              disabled={submitting || missingCount > 0}
            >
              {submitting
                ? t("quizzes.attempt.submitting")
                : t("quizzes.attempt.submit")}
            </button>
          </div>
        </form>
      )}
    </>
  );
}
