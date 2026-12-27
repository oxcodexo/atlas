import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { WikiResolvedEvidence } from "../api";
import { translateCode } from "../errors";
import { hintClass, textLinkClass } from "../lib/styles";
import { Badge } from "./ui/badge";

export function ReviewCitationList({
  citations,
}: {
  citations: WikiResolvedEvidence[];
}) {
  const { t } = useTranslation();

  if (citations.length === 0) {
    return (
      <p className="m-0 text-sm text-muted-foreground">
        {t("review.citations.none")}
      </p>
    );
  }
  return (
    <ul className="m-0 grid min-w-0 list-none gap-2 p-0">
      {citations.map((citation, index) => (
        <li
          key={`${citation.source_id}-${citation.page}-${index}`}
          className="grid min-w-0 gap-2 rounded-lg border border-border bg-card px-3 py-2.5 text-sm"
        >
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <Badge variant="muted" className="shrink-0">
              {t("wiki.page.sourcePage", { page: citation.page ?? "?" })}
            </Badge>
            {citation.citation_anchor ? (
              <Link className={textLinkClass} to={citation.citation_anchor}>
                {t("review.citations.open")}
              </Link>
            ) : (
              <Badge variant="destructive" className="shrink-0">
                {t("review.citations.broken")}
              </Badge>
            )}
            {citation.source ? (
              <span className="min-w-0 break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">
                {citation.source.title} · v{citation.source.version}
              </span>
            ) : null}
          </div>
          {citation.quote ? (
            <blockquote className="m-0 min-w-0 break-words border-l-[3px] border-primary pl-3 text-sm italic leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
              {citation.quote}
            </blockquote>
          ) : null}
          {citation.issues.length > 0 ? (
            <p className={hintClass}>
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
