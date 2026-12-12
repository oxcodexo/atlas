import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { ApiError, getQuiz, type Quiz } from "../api";
import { translateApiError, translateCode } from "../errors";
import { formatDate, formatNumber } from "../format";
import {
  QUIZ_DIFFICULTY_CLASS,
  QUIZ_ITEM_STATUS_CLASS,
  QUIZ_STATUS_CLASS,
  quizDifficultyLabel,
  quizItemStatusLabel,
  quizLanguageLabel,
  quizModeLabel,
  quizStatusLabel,
} from "../quizzes";
import { originLabel } from "../wiki";

export function QuizDetailPage() {
  const { t, i18n } = useTranslation();
  const { quizId = "" } = useParams<{ quizId: string }>();

  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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

  useEffect(() => {
    void load();
  }, [load]);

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
        <div className="badges">
          <span className={`badge ${QUIZ_STATUS_CLASS[quiz.status]}`}>
            {quizStatusLabel(t, quiz.status)}
          </span>
          {quiz.tier === "exam-critical" ? (
            <span className="badge pending">
              {t("quizzes.badge.examCritical")}
            </span>
          ) : null}
          <span
            className={`badge ${QUIZ_DIFFICULTY_CLASS[quiz.difficulty]}`}
          >
            {quizDifficultyLabel(t, quiz.difficulty)}
          </span>
          <span className="badge neutral">{quizModeLabel(t, quiz.mode)}</span>
          {quiz.ai_generated ? (
            <span className="badge pending">{t("quizzes.badge.ai")}</span>
          ) : null}
        </div>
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

      <article className="panel">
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

      {quiz.items.length === 0 ? (
        <p className="muted">{t("quizzes.detail.noItems")}</p>
      ) : (
        <ol className="quiz-items" data-testid="quiz-items">
          {quiz.items.map((item) => {
            const correctChoice = item.answer_key.choice_id;
            return (
              <li className="panel quiz-item" key={item.id}>
                <div className="wiki-result-heading">
                  <h2>
                    {t("quizzes.detail.question", {
                      number: item.position,
                    })}
                  </h2>
                  <div className="badges">
                    <span
                      className={`badge ${
                        QUIZ_DIFFICULTY_CLASS[item.difficulty]
                      }`}
                    >
                      {quizDifficultyLabel(t, item.difficulty)}
                    </span>
                    <span
                      className={`badge ${
                        QUIZ_ITEM_STATUS_CLASS[item.status]
                      }`}
                    >
                      {quizItemStatusLabel(t, item.status)}
                    </span>
                    {item.ai_generated ? (
                      <span className="badge pending">
                        {t("quizzes.badge.ai")}
                      </span>
                    ) : null}
                  </div>
                </div>

                <p className="quiz-prompt">{item.prompt}</p>

                {item.choices.length > 0 ? (
                  <ul className="quiz-choices">
                    {item.choices.map((choice) => {
                      const correct = choice.id === correctChoice;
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

                {typeof item.answer_key.value === "number" ? (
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

                <div className="quiz-rationale">
                  <h3>{t("quizzes.detail.rationale")}</h3>
                  <p>{item.rationale}</p>
                </div>

                <p className="muted quiz-concept-meta">
                  {t("quizzes.detail.concepts")}: {item.concept_ids.join(", ")}
                </p>

                <div className="quiz-citations">
                  <h3>{t("quizzes.detail.citations")}</h3>
                  {item.citations.length === 0 ? (
                    <p className="muted">{t("quizzes.detail.noCitations")}</p>
                  ) : (
                    <ul className="wiki-evidence">
                      {item.citations.map((citation, index) => (
                        <li
                          key={`${citation.source_id}-${citation.page}-${index}`}
                        >
                          <div className="badges">
                            <span className="badge neutral">
                              {t("wiki.page.sourcePage", {
                                page: citation.page ?? "?",
                              })}
                            </span>
                            {citation.citation_anchor ? (
                              <Link to={citation.citation_anchor}>
                                {t("quizzes.detail.openCitation")}
                              </Link>
                            ) : (
                              <span className="badge down">
                                {t("quizzes.detail.brokenCitation")}
                              </span>
                            )}
                            {citation.source ? (
                              <span className="muted">
                                {citation.source.title} · v
                                {citation.source.version}
                              </span>
                            ) : null}
                          </div>
                          {citation.quote ? (
                            <blockquote>{citation.quote}</blockquote>
                          ) : null}
                          {citation.issues.length > 0 ? (
                            <p className="muted">
                              {citation.issues
                                .map((issue) =>
                                  translateCode(
                                    issue.code,
                                    issue.details,
                                    issue.message,
                                    t,
                                  ),
                                )
                                .join(" · ")}
                            </p>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
