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
    <ol className="m-0 grid min-w-0 list-none gap-2 p-0">
      {criteria.map((criterion) => (
        <li
          key={criterion.criterion_id}
          className="grid min-w-0 gap-2 rounded-lg border border-border bg-card p-3"
        >
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <h4 className="m-0 min-w-0 flex-1 break-words text-sm font-semibold leading-snug text-foreground [overflow-wrap:anywhere]">
              {criterion.criterion}
            </h4>
            <Badge variant="muted" className="shrink-0">
              {t("review.rubric.points", {
                points: formatNumber(
                  criterion.points * 100,
                  i18n.language,
                ),
              })}
            </Badge>
          </div>
          <p className={mutedClass}>{criterion.feedback}</p>
          <ReviewCitationList citations={criterion.citations ?? []} />
        </li>
      ))}
    </ol>
  );
}
