import { useTranslation } from "react-i18next";

import type {
  Quiz,
  QuizAttempt,
  QuizAttemptFeedback,
  QuizItem,
} from "../api";
import { formatDate, formatDuration, formatNumber } from "../format";
import { QuizCitationList, QuizItemBadges } from "./QuizCitations";
import { QuizRubricFeedback } from "./QuizRubricFeedback";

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
  const sandboxCode = answer.sandbox?.feedback_code;
  const sandboxFeedbackKey =
    sandboxCode && sandboxCode !== "syntax_error"
      ? `quizzes.attempt.sandboxFeedbackCode.${sandboxCode}`
      : null;
  const sandboxFeedback =
    answer.sandbox === undefined
      ? ""
      : sandboxFeedbackKey !== null && i18n.exists(sandboxFeedbackKey)
        ? t(sandboxFeedbackKey, {
            count: answer.sandbox.tests_passed,
            failed: answer.sandbox.tests_failed,
            total: answer.sandbox.tests_passed + answer.sandbox.tests_failed,
          })
        : answer.sandbox.feedback;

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
          {item ? <QuizItemBadges item={item} /> : null}
        </div>
      </div>

      <p className="quiz-prompt">{answer.prompt}</p>

      {answer.mode === "multiple_choice" ? (
        item && item.choices.length > 0 ? (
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
          <ul className="quiz-choices">
            {answer.response.choice_text ? (
              <li
                className={`quiz-choice${
                  answer.is_correct ? " correct" : " incorrect"
                }`}
              >
                <span className="quiz-choice-id">
                  {answer.response.choice_id}
                </span>
                <span>{answer.response.choice_text}</span>
                <span className="badge neutral">
                  {t("quizzes.attempt.yourAnswer")}
                </span>
              </li>
            ) : null}
            {!answer.is_correct && answer.answer_key.choice_text ? (
              <li className="quiz-choice correct">
                <span className="quiz-choice-id">
                  {answer.answer_key.choice_id}
                </span>
                <span>{answer.answer_key.choice_text}</span>
                <span className="badge ok">
                  {t("quizzes.detail.correctChoice")}
                </span>
              </li>
            ) : null}
          </ul>
        )
      ) : answer.mode === "code" ? (
        <div
          className="quiz-code-answer"
          data-testid={`quiz-code-feedback-${answer.item_id}`}
        >
          <div className="quiz-code-response">
            <h3>{t("quizzes.attempt.yourCode")}</h3>
            <pre>
              <code>
                {typeof answer.response.value === "string"
                  ? answer.response.value
                  : ""}
              </code>
            </pre>
          </div>
          {answer.sandbox ? (
            <div className="quiz-sandbox">
              <div className="wiki-result-heading">
                <h3>{t("quizzes.attempt.sandboxFeedback")}</h3>
                <div className="badges">
                  <span
                    className={`badge ${
                      answer.sandbox.status === "passed"
                        ? "ok"
                        : answer.sandbox.status === "failed"
                          ? "down"
                          : "pending"
                    }`}
                  >
                    {t(
                      `quizzes.attempt.sandboxStatus.${answer.sandbox.status}`,
                    )}
                  </span>
                  <span className="badge neutral">
                    {t("quizzes.attempt.sandboxTests", {
                      passed: formatNumber(
                        answer.sandbox.tests_passed,
                        i18n.language,
                      ),
                      failed: formatNumber(
                        answer.sandbox.tests_failed,
                        i18n.language,
                      ),
                    })}
                  </span>
                </div>
              </div>
              <p>{sandboxFeedback}</p>
            </div>
          ) : null}
        </div>
      ) : answer.mode === "short_answer" ? (
        <div className="quiz-short-answer">
          <div className="quiz-short-answer-response">
            <h3>{t("quizzes.attempt.yourAnswer")}</h3>
            <p>
              {typeof answer.response.value === "string"
                ? answer.response.value
                : (answer.response.raw ?? "")}
            </p>
          </div>
          {answer.answer_key.reference_answer ? (
            <div className="quiz-short-answer-reference">
              <h3>{t("quizzes.attempt.referenceAnswer")}</h3>
              <p>{answer.answer_key.reference_answer}</p>
            </div>
          ) : null}
          {answer.judge ? (
            <div
              className="quiz-judge"
              data-testid={`quiz-judge-${answer.item_id}`}
            >
              <div className="wiki-result-heading">
                <h3>{t("quizzes.attempt.rubricFeedback")}</h3>
                <div className="badges">
                  <span
                    className={`badge ${
                      answer.judge.high_confidence ? "ok" : "pending"
                    }`}
                  >
                    {answer.judge.high_confidence
                      ? t("quizzes.attempt.judgeConfidence", {
                          confidence: formatNumber(
                            answer.judge.confidence * 100,
                            i18n.language,
                          ),
                        })
                      : t("quizzes.attempt.judgeReviewLabel", {
                          status: t(
                            `quizzes.attempt.judgeReviewStatus.${answer.judge.review_status}`,
                          ),
                        })}
                  </span>
                  <span className="badge neutral">
                    {t("quizzes.attempt.judgeScore", {
                      score: formatNumber(
                        answer.judge.score * 100,
                        i18n.language,
                      ),
                    })}
                  </span>
                </div>
              </div>
              <p>{answer.judge.feedback}</p>
              <QuizRubricFeedback criteria={answer.judge.criteria} />
              {answer.judge.review_status === "pending" ? (
                <p
                  className="muted"
                  data-testid={`quiz-judge-review-pending-${answer.item_id}`}
                >
                  {t("quizzes.attempt.judgeReviewNotice")}
                </p>
              ) : null}
              {answer.judge.review_status === "approved" ? (
                <p
                  className="muted"
                  data-testid={`quiz-judge-review-approved-${answer.item_id}`}
                >
                  {t("quizzes.attempt.judgeReviewApproved")}
                </p>
              ) : null}
              {answer.judge.review_status === "rejected" ? (
                <p
                  className="muted"
                  data-testid={`quiz-judge-review-rejected-${answer.item_id}`}
                >
                  {t("quizzes.attempt.judgeReviewRejected")}
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : (
        <div className="quiz-numeric-answer">
          <p>
            <strong>{t("quizzes.attempt.yourAnswer")}:</strong>{" "}
            {answer.response.raw ??
              (typeof answer.response.value === "number"
                ? formatNumber(answer.response.value, i18n.language)
                : "")}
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
        <QuizCitationList citations={answer.citations} />
      </div>
    </li>
  );
}

export function QuizAttemptResult({
  quiz,
  attempt,
  onRetake,
}: {
  quiz: Quiz;
  attempt: QuizAttempt;
  onRetake: () => void;
}) {
  const { t, i18n } = useTranslation();

  return (
    <article className="panel quiz-result" data-testid="quiz-attempt-result">
      <div className="quiz-result-heading">
        <div>
          <h2>{t("quizzes.attempt.resultTitle")}</h2>
          <p className="muted">
            {t("quizzes.attempt.submittedAt", {
              date: formatDate(attempt.submitted_at, i18n.language),
            })}
          </p>
        </div>
        <div className="quiz-score">
          <strong>{formatNumber(attempt.score * 100, i18n.language)}%</strong>
          <span className="muted">
            {t("quizzes.attempt.correctCount", {
              correct: formatNumber(attempt.correct_count, i18n.language),
              total: formatNumber(attempt.item_count, i18n.language),
            })}
          </span>
          <span className="muted">
            {formatDuration(attempt.duration_seconds)}
          </span>
        </div>
      </div>

      <ol className="quiz-items">
        {attempt.answers.map((answer) => (
          <AttemptFeedbackItem
            key={answer.item_id}
            answer={answer}
            item={quiz.items.find((item) => item.id === answer.item_id)}
          />
        ))}
      </ol>

      <div className="quiz-runner-actions">
        <button type="button" className="primary" onClick={onRetake}>
          {t("quizzes.attempt.retry")}
        </button>
      </div>
    </article>
  );
}
