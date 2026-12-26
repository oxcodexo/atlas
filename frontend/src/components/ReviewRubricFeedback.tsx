import { useTranslation } from "react-i18next";

import type { QuizJudgeCriterion } from "../api";
import { formatNumber } from "../format";
import { mutedClass } from "../lib/styles";
import { ReviewCitationList } from "./ReviewCitations";
import { Badge } from "./ui/badge";

export function ReviewRubricFeedback({
  criteria,
}: {
  criteria: QuizJudgeCriterion[];
}) {
  const { t, i18n } = useTranslation();

  return (
    <ol className="m-0 grid list-none gap-2 p-0">
      {criteria.map((criterion) => (
        <li
          key={criterion.criterion_id}
          className="grid gap-1.5 rounded-lg border border-border bg-card p-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="m-0 text-sm font-semibold text-foreground">
              {criterion.criterion}
            </h4>
            <Badge variant="muted">
              {t("review.rubric.points", {
                points: formatNumber(
                  criterion.points * 100,
                  i18n.language,
                ),
              })}
            </Badge>
          </div>
          <p className={mutedClass}>
            {criterion.feedback}
          </p>
          <ReviewCitationList citations={criterion.citations ?? []} />
        </li>
      ))}
    </ol>
  );
}
