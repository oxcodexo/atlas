import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { WikiResolvedEvidence } from "../api";
import { translateCode } from "../errors";

export function ReviewCitationList({
  citations,
}: {
  citations: WikiResolvedEvidence[];
}) {
  const { t } = useTranslation();

  if (citations.length === 0) {
    return <p className="muted">{t("review.citations.none")}</p>;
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
                {t("review.citations.open")}
              </Link>
            ) : (
              <span className="badge down">
                {t("review.citations.broken")}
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
