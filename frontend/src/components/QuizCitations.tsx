import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { QuizItem, WikiResolvedEvidence } from "../api";
import { translateCode } from "../errors";
import {
  QUIZ_DIFFICULTY_CLASS,
  QUIZ_ITEM_STATUS_CLASS,
  quizDifficultyLabel,
  quizItemStatusLabel,
} from "../quizzes";

export function QuizCitationList({
  citations,
}: {
  citations: WikiResolvedEvidence[];
}) {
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

export function QuizItemBadges({ item }: { item: QuizItem }) {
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
