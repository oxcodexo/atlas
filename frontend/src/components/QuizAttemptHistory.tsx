import { useTranslation } from "react-i18next";

import type { QuizAttempt } from "../api";
import { formatDate, formatDuration, formatNumber } from "../format";

export function QuizAttemptHistory({
  attempts,
  error,
}: {
  attempts: QuizAttempt[];
  error: string | null;
}) {
  const { t, i18n } = useTranslation();

  if (!error && attempts.length === 0) {
    return null;
  }

  return (
    <>
      {error ? (
        <p className="form-error" data-testid="quiz-attempt-history-error">
          {error}
        </p>
      ) : null}

      {attempts.length > 0 ? (
        <article className="panel" data-testid="quiz-attempt-history">
          <h2>{t("quizzes.attempt.history")}</h2>
          <ol className="quiz-attempt-list">
            {attempts.map((attempt) => (
              <li key={attempt.id} className="quiz-attempt-row">
                <div>
                  <strong>
                    {t("quizzes.attempt.historyScore", {
                      score: formatNumber(attempt.score * 100, i18n.language),
                    })}
                  </strong>
                  <span className="muted">
                    {" · "}
                    {t("quizzes.attempt.correctCount", {
                      correct: formatNumber(
                        attempt.correct_count,
                        i18n.language,
                      ),
                      total: formatNumber(attempt.item_count, i18n.language),
                    })}
                  </span>
                </div>
                <div className="muted quiz-attempt-meta">
                  {formatDate(attempt.submitted_at, i18n.language)}
                  {" · "}
                  {t("quizzes.attempt.durationValue", {
                    duration: formatDuration(attempt.duration_seconds),
                  })}
                  {attempts[0]?.id === attempt.id ? (
                    <>
                      {" · "}
                      <span className="badge neutral">
                        {t("quizzes.attempt.latest")}
                      </span>
                    </>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        </article>
      ) : null}
    </>
  );
}
