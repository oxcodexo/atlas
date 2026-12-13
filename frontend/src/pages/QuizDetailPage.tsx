import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import {
  ApiError,
  getQuiz,
  listQuizAttempts,
  type Quiz,
  type QuizAttempt,
} from "../api";
import { QuizAttemptHistory } from "../components/QuizAttemptHistory";
import { QuizAttemptResult } from "../components/QuizAttemptResult";
import { QuizBadges } from "../components/QuizBadges";
import { QuizCitationList, QuizItemBadges } from "../components/QuizCitations";
import { QuizRunner } from "../components/QuizRunner";
import { translateApiError, translateCode } from "../errors";
import { formatDate, formatNumber } from "../format";
import { quizLanguageLabel } from "../quizzes";
import { originLabel } from "../wiki";

export function QuizDetailPage() {
  const { t, i18n } = useTranslation();
  const { quizId = "" } = useParams<{ quizId: string }>();

  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [attempts, setAttempts] = useState<QuizAttempt[]>([]);
  const [result, setResult] = useState<QuizAttempt | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await getQuiz(quizId);
      setQuiz(body.quiz);
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 404) {
        setError(t("quizzes.detail.notFound"));
      } else {
        setError(translateApiError(caught, t, "quizzes.detail.loadFailed"));
      }
    } finally {
      setLoading(false);
    }
  }, [quizId, t]);

  const loadAttempts = useCallback(async () => {
    try {
      const body = await listQuizAttempts(quizId);
      setAttempts(body.items);
      setHistoryError(null);
    } catch (caught) {
      setHistoryError(
        translateApiError(caught, t, "quizzes.attempt.historyFailed"),
      );
    }
  }, [quizId, t]);

  useEffect(() => {
    void load();
    void loadAttempts();
  }, [load, loadAttempts]);

  if (loading) {
    return (
      <section className="page-section">
        <p className="muted">{t("quizzes.detail.loading")}</p>
      </section>
    );
  }

  if (error || !quiz) {
    return (
      <section className="page-section">
        <Link to="/quizzes">{t("quizzes.detail.back")}</Link>
        <p className="form-error">{error ?? t("quizzes.detail.notFound")}</p>
      </section>
    );
  }

  const provenance = quiz.provenance;
  const failed = quiz.status === "failed" && quiz.error_detail;
  const revealAnswers = quiz.status === "pending_review";
  const canTake = quiz.status === "approved" && quiz.items.length > 0;
  const wikiPageIds = Array.isArray(provenance.wiki_page_ids)
    ? provenance.wiki_page_ids
    : [];

  return (
    <section className="page-section">
      <div>
        <Link to="/quizzes">{t("quizzes.detail.back")}</Link>
      </div>

      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("quizzes.eyebrow")}</p>
          <h1>{quiz.title || t("quizzes.detail.untitled")}</h1>
          <p className="muted">
            {quiz.course.toUpperCase()} ·{" "}
            {t("quizzes.itemCount", {
              count: quiz.item_count,
              formatted: formatNumber(quiz.item_count, i18n.language),
            })}
          </p>
        </div>
        <QuizBadges quiz={quiz} />
      </header>

      {quiz.status === "pending_review" ? (
        <p className="notice" data-testid="quiz-pending-review">
          {t("quizzes.detail.pendingReviewNotice")}{" "}
          <Link to="/review">{t("quizzes.detail.openReview")}</Link>
        </p>
      ) : null}

      {failed && quiz.error_detail ? (
        <article className="panel" data-testid="quiz-failure">
          <h2>{t("quizzes.detail.failure")}</h2>
          <p className="form-error">
            {translateCode(
              quiz.error_detail.code,
              {
                attempts: quiz.error_detail.attempts,
                quiz_id: quiz.id,
              },
              quiz.error_detail.message ?? t("quizzes.detail.loadFailed"),
              t,
            )}
          </p>
          <p className="muted">{t("quizzes.detail.failureHint")}</p>
          {typeof quiz.error_detail.attempts === "number" ? (
            <p className="muted">
              {t("quizzes.detail.attemptsValue", {
                count: quiz.error_detail.attempts,
                formatted: formatNumber(
                  quiz.error_detail.attempts,
                  i18n.language,
                ),
              })}
            </p>
          ) : null}
          {quiz.error_detail.validation_errors?.length ? (
            <ul className="quiz-validation-errors">
              {quiz.error_detail.validation_errors.map((issue, index) => (
                <li key={`${issue.code}-${index}`}>
                  {translateCode(issue.code, issue.details, issue.message, t)}
                </li>
              ))}
            </ul>
          ) : null}
        </article>
      ) : null}

      <article className="panel" data-testid="quiz-provenance">
        <h2>{t("quizzes.detail.provenance")}</h2>
        <dl className="quiz-meta">
          <dt>{t("quizzes.detail.model")}</dt>
          <dd>{provenance.model ?? t("common.unknown")}</dd>
          <dt>{t("quizzes.detail.attempts")}</dt>
          <dd>
            {typeof provenance.attempts === "number"
              ? formatNumber(provenance.attempts, i18n.language)
              : t("common.unknown")}
          </dd>
          <dt>{t("quizzes.detail.evidenceCount")}</dt>
          <dd>
            {typeof provenance.evidence_count === "number"
              ? formatNumber(provenance.evidence_count, i18n.language)
              : t("common.unknown")}
          </dd>
          <dt>{t("quizzes.detail.language")}</dt>
          <dd>
            {quizLanguageLabel(t, quiz.language)} ·{" "}
            {t(`quizzes.languageSource.${quiz.language_source}`)}
          </dd>
          <dt>{t("quizzes.detail.origin")}</dt>
          <dd>{originLabel(t, quiz.origin)}</dd>
          <dt>{t("quizzes.detail.requested")}</dt>
          <dd>
            {provenance.requested_at
              ? formatDate(provenance.requested_at, i18n.language)
              : t("common.unknown")}
          </dd>
          <dt>{t("quizzes.detail.generatedAt")}</dt>
          <dd>
            {provenance.generated_at
              ? formatDate(provenance.generated_at, i18n.language)
              : t("common.unknown")}
          </dd>
          <dt>{t("quizzes.detail.createdBy")}</dt>
          <dd>{quiz.created_by}</dd>
        </dl>
        {wikiPageIds.length > 0 ? (
          <div className="quiz-sources">
            <h3>{t("quizzes.detail.wikiPages")}</h3>
            <ul>
              {wikiPageIds.map((pageId) => (
                <li key={pageId}>
                  <Link to={`/wiki/${encodeURIComponent(pageId)}`}>
                    {pageId}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </article>

      {canTake && !result ? (
        <QuizRunner
          quiz={quiz}
          onSubmitted={(attempt) => {
            setResult(attempt);
            setAttempts((current) => [attempt, ...current]);
          }}
        />
      ) : null}

      {result ? (
        <QuizAttemptResult
          quiz={quiz}
          attempt={result}
          onRetake={() => setResult(null)}
        />
      ) : null}

      <QuizAttemptHistory attempts={attempts} error={historyError} />

      {!canTake && quiz.items.length > 0 ? (
        <ol className="quiz-items" data-testid="quiz-items">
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

              {item.choices.length > 0 ? (
                <ul className="quiz-choices">
                  {item.choices.map((choice) => {
                    const correct =
                      revealAnswers &&
                      choice.id === item.answer_key.choice_id;
                    return (
                      <li
                        key={choice.id}
                        className={`quiz-choice${correct ? " correct" : ""}`}
                      >
                        <span className="quiz-choice-id">{choice.id}</span>
                        <span>{choice.text}</span>
                        {correct ? (
                          <span className="badge ok">
                            {t("quizzes.detail.correctChoice")}
                          </span>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              ) : null}

              {revealAnswers && typeof item.answer_key.value === "number" ? (
                <p className="quiz-numeric-answer">
                  <strong>{t("quizzes.detail.numericAnswer")}</strong>{" "}
                  {formatNumber(item.answer_key.value, i18n.language)}
                  {typeof item.answer_key.tolerance === "number" ? (
                    <>
                      {" ± "}
                      {formatNumber(item.answer_key.tolerance, i18n.language)}
                    </>
                  ) : null}
                </p>
              ) : null}

              {revealAnswers &&
              item.mode === "short_answer" &&
              typeof item.answer_key.reference_answer === "string" ? (
                <div className="quiz-rationale">
                  <h3>{t("quizzes.detail.referenceAnswer")}</h3>
                  <p>{item.answer_key.reference_answer}</p>
                  {item.answer_key.rubric?.length ? (
                    <>
                      <h3>{t("quizzes.detail.rubric")}</h3>
                      <ul className="quiz-rubric-list">
                        {item.answer_key.rubric.map((criterion) => (
                          <li key={criterion.id}>
                            <strong>{criterion.criterion}</strong>
                            <p>{criterion.description}</p>
                          </li>
                        ))}
                      </ul>
                    </>
                  ) : null}
                </div>
              ) : null}

              {revealAnswers && item.mode === "code" ? (
                <div className="quiz-rationale">
                  <h3>{t("quizzes.detail.exercise")}</h3>
                  <p>
                    <code>{item.answer_key.exercise_id}</code>
                    {item.answer_key.function_name
                      ? ` · ${item.answer_key.function_name}`
                      : ""}
                  </p>
                  {item.starter_code ? (
                    <>
                      <h3>{t("quizzes.detail.starterCode")}</h3>
                      <pre>
                        <code>{item.starter_code}</code>
                      </pre>
                    </>
                  ) : null}
                </div>
              ) : null}

              {revealAnswers ? (
                <div className="quiz-rationale">
                  <h3>{t("quizzes.detail.rationale")}</h3>
                  <p>{item.rationale}</p>
                </div>
              ) : null}

              <p className="muted quiz-concept-meta">
                {t("quizzes.detail.concepts")}: {item.concept_ids.join(", ")}
              </p>

              <div className="quiz-citations">
                <h3>{t("quizzes.detail.citations")}</h3>
                <QuizCitationList citations={item.citations} />
              </div>
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
