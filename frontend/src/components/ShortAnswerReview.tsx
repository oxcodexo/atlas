import { useTranslation } from "react-i18next";

import type { ReviewStatus, ShortAnswerReviewProposal } from "../api";
import { formatNumber } from "../format";
import { QuizCitationList } from "./QuizCitations";

export function ShortAnswerReview({
  proposal,
  status,
}: {
  proposal: Record<string, unknown>;
  status?: ReviewStatus;
}) {
  const { t, i18n } = useTranslation();
  const data = proposal as ShortAnswerReviewProposal;
  const criteria = Array.isArray(data.criteria) ? data.criteria : [];
  const citations = Array.isArray(data.citations) ? data.citations : [];

  return (
    <section className="review-short-answer" data-testid="review-short-answer">
      <h3>{t("review.shortAnswer.title")}</h3>
      <p className="muted">
        {status === "approved"
          ? t("review.shortAnswer.approvedNote")
          : status === "rejected"
            ? t("review.shortAnswer.rejectedNote")
            : t("review.shortAnswer.reviewNote")}
      </p>

      {data.prompt ? (
        <div className="review-short-answer-block">
          <span className="muted">{t("review.shortAnswer.prompt")}</span>
          <p className="quiz-prompt">{data.prompt}</p>
        </div>
      ) : null}

      <dl className="review-meta">
        {typeof data.score === "number" ? (
          <div>
            <dt>{t("review.shortAnswer.score")}</dt>
            <dd>{formatNumber(data.score * 100, i18n.language)}%</dd>
          </div>
        ) : null}
        {typeof data.confidence === "number" ? (
          <div>
            <dt>{t("review.shortAnswer.confidence")}</dt>
            <dd>{formatNumber(data.confidence * 100, i18n.language)}%</dd>
          </div>
        ) : null}
        {data.difficulty ? (
          <div>
            <dt>{t("review.shortAnswer.difficulty")}</dt>
            <dd>{data.difficulty}</dd>
          </div>
        ) : null}
        {data.model ? (
          <div>
            <dt>{t("review.shortAnswer.model")}</dt>
            <dd>
              <code>{data.model}</code>
            </dd>
          </div>
        ) : null}
      </dl>

      {data.answer ? (
        <div className="review-short-answer-block">
          <h4>{t("review.shortAnswer.answer")}</h4>
          <p>{data.answer}</p>
        </div>
      ) : null}

      {data.reference_answer ? (
        <div className="review-short-answer-block">
          <h4>{t("review.shortAnswer.reference")}</h4>
          <p>{data.reference_answer}</p>
        </div>
      ) : null}

      {data.feedback ? (
        <div className="review-short-answer-block">
          <h4>{t("review.shortAnswer.feedback")}</h4>
          <p>{data.feedback}</p>
        </div>
      ) : null}

      {criteria.length > 0 ? (
        <div className="review-short-answer-block">
          <h4>{t("review.shortAnswer.criteria")}</h4>
          <ol className="quiz-rubric-feedback">
            {criteria.map((criterion) => (
              <li key={criterion.criterion_id} className="quiz-rubric-criterion">
                <div className="wiki-result-heading">
                  <strong>{criterion.criterion}</strong>
                  <span className="badge neutral">
                    {t("review.shortAnswer.points", {
                      points: formatNumber(
                        criterion.points * 100,
                        i18n.language,
                      ),
                    })}
                  </span>
                </div>
                <p>{criterion.feedback}</p>
                <QuizCitationList citations={criterion.citations ?? []} />
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {citations.length > 0 ? (
        <div className="review-short-answer-block">
          <h4>{t("review.shortAnswer.citations")}</h4>
          <QuizCitationList citations={citations} />
        </div>
      ) : null}
    </section>
  );
}
