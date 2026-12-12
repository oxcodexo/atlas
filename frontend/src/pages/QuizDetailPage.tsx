import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import {
  ApiError,
  getQuiz,
  listQuizAttempts,
  submitQuizAttempt,
  type Quiz,
  type QuizAttempt,
  type QuizAttemptFeedback,
  type QuizItem,
  type WikiResolvedEvidence,
} from "../api";
import { QuizBadges } from "../components/QuizBadges";
import { translateApiError, translateCode } from "../errors";
import { formatDate, formatDuration, formatNumber } from "../format";
import {
  QUIZ_DIFFICULTY_CLASS,
  QUIZ_ITEM_STATUS_CLASS,
  quizDifficultyLabel,
  quizItemStatusLabel,
  quizLanguageLabel,
} from "../quizzes";
import { originLabel } from "../wiki";

function CitationList({ citations }: { citations: WikiResolvedEvidence[] }) {
  const { t } = useTranslation();

  if (citations.length === 0) {
    return <p className="muted">{t("quizzes.detail.noCitations")}</p>;
  }
  return (
    <ul className="wiki-evidence">
      {citations.map((citation, index) => (
        <li key={`${citation.source_id}-${citation.page}-${index}`}>
          <div className="badges">
            <span className="badge neutral">
              {t("wiki.page.sourcePage", { page: citation.page ?? "?" })}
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
                {citation.source.title} · v{citation.source.version}
              </span>
            ) : null}
          </div>
          {citation.quote ? <blockquote>{citation.quote}</blockquote> : null}
          {citation.issues.length > 0 ? (
            <p className="muted">
              {citation.issues
                .map((issue) =>
                  translateCode(issue.code, issue.details, issue.message, t),
                )
                .join(" · ")}
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function ItemBadges({ item }: { item: QuizItem }) {
  const { t } = useTranslation();

  return (
    <div className="badges">
      <span className={`badge ${QUIZ_DIFFICULTY_CLASS[item.difficulty]}`}>
        {quizDifficultyLabel(t, item.difficulty)}
      </span>
      <span className={`badge ${QUIZ_ITEM_STATUS_CLASS[item.status]}`}>
        {quizItemStatusLabel(t, item.status)}
      </span>
      {item.ai_generated ? (
        <span className="badge pending">{t("quizzes.badge.ai")}</span>
      ) : null}
    </div>
  );
}

function AttemptFeedbackItem({
  answer,
  item,
}: {
  answer: QuizAttemptFeedback;
  item: QuizItem | undefined;
}) {
  const { t, i18n } = useTranslation();
  const selectedChoice = answer.response.choice_id;
  const correctChoice = answer.answer_key.choice_id;

  return (
    <li
      className={`panel quiz-item ${
        answer.is_correct ? "is-correct" : "is-incorrect"
      }`}
      data-testid={`quiz-feedback-${answer.item_id}`}
    >
      <div className="wiki-result-heading">
        <h2>
          {t("quizzes.detail.question", {
            number: answer.position,
          })}
        </h2>
        <div className="badges">
          <span className={`badge ${answer.is_correct ? "ok" : "down"}`}>
            {answer.is_correct
              ? t("quizzes.attempt.correct")
              : t("quizzes.attempt.incorrect")}
          </span>
          {item ? <ItemBadges item={item} /> : null}
        </div>
      </div>

      <p className="quiz-prompt">{answer.prompt}</p>

      {item && item.choices.length > 0 ? (
        <ul className="quiz-choices">
          {item.choices.map((choice) => {
            const selected = selectedChoice === choice.id;
            const correct = correctChoice === choice.id;
            return (
              <li
                key={choice.id}
                className={`quiz-choice${correct ? " correct" : ""}${
                  selected && !correct ? " incorrect" : ""
                }`}
              >
                <span className="quiz-choice-id">{choice.id}</span>
                <span>{choice.text}</span>
                {selected ? (
                  <span className="badge neutral">
                    {t("quizzes.attempt.yourAnswer")}
                  </span>
                ) : null}
                {correct ? (
                  <span className="badge ok">
                    {t("quizzes.detail.correctChoice")}
                  </span>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="quiz-numeric-answer">
          <p>
            <strong>{t("quizzes.attempt.yourAnswer")}:</strong>{" "}
            {answer.response.raw ??
              formatNumber(answer.response.value ?? 0, i18n.language)}
          </p>
          <p>
            <strong>{t("quizzes.attempt.expectedAnswer")}:</strong>{" "}
            {formatNumber(answer.answer_key.value ?? 0, i18n.language)}
            {typeof answer.answer_key.tolerance === "number" ? (
              <>
                {" ± "}
                {formatNumber(answer.answer_key.tolerance, i18n.language)}
              </>
            ) : null}
          </p>
        </div>
      )}

      <div className="quiz-rationale">
        <h3>{t("quizzes.detail.rationale")}</h3>
        <p>{answer.rationale}</p>
      </div>

      <p className="muted quiz-concept-meta">
        {t("quizzes.detail.concepts")}: {answer.concept_ids.join(", ")}
      </p>

      <div className="quiz-citations">
        <h3>{t("quizzes.detail.citations")}</h3>
        <CitationList citations={answer.citations} />
      </div>
    </li>
  );
}

export function QuizDetailPage() {
  const { t, i18n } = useTranslation();
  const { quizId = "" } = useParams<{ quizId: string }>();

  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [attempts, setAttempts] = useState<QuizAttempt[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<QuizAttempt | null>(null);
  const [startedAt, setStartedAt] = useState(() => Date.now());
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attemptError, setAttemptError] = useState<string | null>(null);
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

  const canTake = quiz?.status === "approved" && (quiz?.items.length ?? 0) > 0;

  useEffect(() => {
    if (!canTake || result) {
      return;
    }
    const update = () => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    };
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [canTake, result, startedAt]);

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
  const wikiPageIds = Array.isArray(provenance.wiki_page_ids)
    ? provenance.wiki_page_ids
    : [];
  const answeredCount = quiz.items.filter((item) =>
    Boolean(answers[item.id]?.trim()),
  ).length;
  const missingCount = quiz.items.length - answeredCount;

  function setAnswer(itemId: string, value: string) {
    setAnswers((current) => ({ ...current, [itemId]: value }));
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!quiz) {
      return;
    }
    if (missingCount > 0) {
      setAttemptError(t("quizzes.attempt.answerAll"));
      return;
    }
    const duration = Math.max(
      0,
      Math.floor((Date.now() - startedAt) / 1000),
    );
    const payload = quiz.items.map((item) =>
      item.mode === "multiple_choice"
        ? { item_id: item.id, choice_id: answers[item.id] }
        : { item_id: item.id, value: answers[item.id].trim() },
    );
    setSubmitting(true);
    setAttemptError(null);
    try {
      const body = await submitQuizAttempt(quiz.id, {
        answers: payload,
        duration_seconds: duration,
      });
      setResult(body.attempt);
      setAttempts((current) => [body.attempt, ...current]);
    } catch (caught) {
      setAttemptError(
        translateApiError(caught, t, "quizzes.attempt.submitFailed"),
      );
    } finally {
      setSubmitting(false);
    }
  }

  function handleRetake() {
    setResult(null);
    setAnswers({});
    setAttemptError(null);
    setStartedAt(Date.now());
    setElapsedSeconds(0);
  }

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
                  <ItemBadges item={item} />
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
                ) : (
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
                )}
              </li>
            ))}
          </ol>

          {attemptError ? <p className="form-error">{attemptError}</p> : null}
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
      ) : null}

      {result ? (
        <article className="panel quiz-result" data-testid="quiz-attempt-result">
          <div className="quiz-result-heading">
            <div>
              <h2>{t("quizzes.attempt.resultTitle")}</h2>
              <p className="muted">
                {t("quizzes.attempt.submittedAt", {
                  date: formatDate(result.submitted_at, i18n.language),
                })}
              </p>
            </div>
            <div className="quiz-score">
              <strong>
                {formatNumber(result.score * 100, i18n.language)}%
              </strong>
              <span className="muted">
                {t("quizzes.attempt.correctCount", {
                  correct: formatNumber(result.correct_count, i18n.language),
                  total: formatNumber(result.item_count, i18n.language),
                })}
              </span>
              <span className="muted">
                {formatDuration(result.duration_seconds)}
              </span>
            </div>
          </div>

          <ol className="quiz-items">
            {result.answers.map((answer) => (
              <AttemptFeedbackItem
                key={answer.item_id}
                answer={answer}
                item={quiz.items.find((item) => item.id === answer.item_id)}
              />
            ))}
          </ol>

          <div className="quiz-runner-actions">
            <button type="button" className="primary" onClick={handleRetake}>
              {t("quizzes.attempt.retry")}
            </button>
          </div>
        </article>
      ) : null}

      {historyError ? (
        <p className="form-error" data-testid="quiz-attempt-history-error">
          {historyError}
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
                      score: formatNumber(
                        attempt.score * 100,
                        i18n.language,
                      ),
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
                <ItemBadges item={item} />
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
                <CitationList citations={item.citations} />
              </div>
            </li>
          ))}
        </ol>
      ) : null}
    </section>
  );
}
