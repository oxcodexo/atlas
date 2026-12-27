import { useTranslation } from "react-i18next";

import type { ReviewStatus, ShortAnswerReviewProposal } from "../api";
import { formatNumber } from "../format";
import {
  metaLabelClass,
  metaValueClass,
  mutedClass,
  sectionTitleClass,
} from "../lib/styles";
import { ReviewCitationList } from "./ReviewCitations";
import { ReviewRubricFeedback } from "./ReviewRubricFeedback";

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
    <section
      className="grid min-w-0 grid-cols-1 gap-4 rounded-xl border border-border bg-muted/20 p-4"
      data-testid="review-short-answer"
    >
      <div className="grid min-w-0 gap-1.5">
        <h3 className={sectionTitleClass}>{t("review.shortAnswer.title")}</h3>
        <p className={mutedClass}>
          {status === "approved"
            ? t("review.shortAnswer.approvedNote")
            : status === "rejected"
              ? t("review.shortAnswer.rejectedNote")
              : t("review.shortAnswer.reviewNote")}
        </p>
      </div>

      {data.prompt ? (
        <div className="grid min-w-0 gap-1">
          <span className={metaLabelClass}>
            {t("review.shortAnswer.prompt")}
          </span>
          <p className="m-0 min-w-0 break-words text-base font-semibold leading-relaxed text-foreground [overflow-wrap:anywhere]">
            {data.prompt}
          </p>
        </div>
      ) : null}

      <dl className="m-0 grid min-w-0 grid-cols-2 gap-3 rounded-lg border border-border bg-card p-3 sm:grid-cols-4">
        {typeof data.score === "number" ? (
          <div className="grid min-w-0 gap-0.5">
            <dt className={metaLabelClass}>{t("review.shortAnswer.score")}</dt>
            <dd className={metaValueClass}>
              {formatNumber(data.score * 100, i18n.language)}%
            </dd>
          </div>
        ) : null}
        {typeof data.confidence === "number" ? (
          <div className="grid min-w-0 gap-0.5">
            <dt className={metaLabelClass}>
              {t("review.shortAnswer.confidence")}
            </dt>
            <dd className={metaValueClass}>
              {formatNumber(data.confidence * 100, i18n.language)}%
            </dd>
          </div>
        ) : null}
        {data.difficulty ? (
          <div className="grid min-w-0 gap-0.5">
            <dt className={metaLabelClass}>
              {t("review.shortAnswer.difficulty")}
            </dt>
            <dd className={metaValueClass}>{data.difficulty}</dd>
          </div>
        ) : null}
        {data.model ? (
          <div className="grid min-w-0 gap-0.5">
            <dt className={metaLabelClass}>
              {t("review.shortAnswer.model")}
            </dt>
            <dd className={metaValueClass}>
              <code className="inline-block max-w-full break-all rounded bg-muted px-1 py-0.5 font-mono text-[11px]">
                {data.model}
              </code>
            </dd>
          </div>
        ) : null}
      </dl>

      {data.answer ? (
        <div className="grid min-w-0 gap-1">
          <h4 className={metaLabelClass}>{t("review.shortAnswer.answer")}</h4>
          <p className="m-0 min-w-0 whitespace-pre-wrap break-words rounded-lg border border-border bg-card px-3 py-2 text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]">
            {data.answer}
          </p>
        </div>
      ) : null}

      {data.reference_answer ? (
        <div className="grid min-w-0 gap-1">
          <h4 className={metaLabelClass}>
            {t("review.shortAnswer.reference")}
          </h4>
          <p className="m-0 min-w-0 whitespace-pre-wrap break-words rounded-lg border border-border bg-card px-3 py-2 text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]">
            {data.reference_answer}
          </p>
        </div>
      ) : null}

      {data.feedback ? (
        <div className="grid min-w-0 gap-1">
          <h4 className={metaLabelClass}>{t("review.shortAnswer.feedback")}</h4>
          <p className="m-0 min-w-0 whitespace-pre-wrap break-words rounded-lg border border-primary/25 bg-accent/25 px-3 py-2 text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]">
            {data.feedback}
          </p>
        </div>
      ) : null}

      {criteria.length > 0 ? (
        <div className="grid min-w-0 gap-2">
          <h4 className={metaLabelClass}>
            {t("review.shortAnswer.criteria")}
          </h4>
          <ReviewRubricFeedback criteria={criteria} />
        </div>
      ) : null}

      {citations.length > 0 ? (
        <div className="grid min-w-0 gap-2">
          <h4 className={metaLabelClass}>
            {t("review.shortAnswer.citations")}
          </h4>
          <ReviewCitationList citations={citations} />
        </div>
      ) : null}
    </section>
  );
}
