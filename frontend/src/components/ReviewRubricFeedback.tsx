import { useTranslation } from "react-i18next";

import type { QuizJudgeCriterion } from "../api";
import { formatNumber } from "../format";
import { ReviewCitationList } from "./ReviewCitations";

export function ReviewRubricFeedback({
  criteria,
}: {
  criteria: QuizJudgeCriterion[];
}) {
  const { t, i18n } = useTranslation();

  return (
    <ol className="review-rubric-feedback">
      {criteria.map((criterion) => (
        <li key={criterion.criterion_id} className="review-rubric-criterion">
          <div className="wiki-result-heading">
            <h4>{criterion.criterion}</h4>
            <span className="badge neutral">
              {t("review.rubric.points", {
                points: formatNumber(
                  criterion.points * 100,
                  i18n.language,
                ),
              })}
            </span>
          </div>
          <p>{criterion.feedback}</p>
          <ReviewCitationList citations={criterion.citations ?? []} />
        </li>
      ))}
    </ol>
  );
}
