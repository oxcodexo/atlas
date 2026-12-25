import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { WikiResolvedEvidence } from "../api";
import { translateCode } from "../errors";
import { Badge } from "./ui/badge";

const linkClass =
  "text-xs font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";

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
    <ul className="m-0 grid list-none gap-2 p-0">
      {citations.map((citation, index) => (
        <li
          key={`${citation.source_id}-${citation.page}-${index}`}
          className="grid gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-sm"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="muted">
              {t("wiki.page.sourcePage", { page: citation.page ?? "?" })}
            </Badge>
            {citation.citation_anchor ? (
              <Link className={linkClass} to={citation.citation_anchor}>
                {t("review.citations.open")}
              </Link>
            ) : (
              <Badge variant="destructive">
                {t("review.citations.broken")}
              </Badge>
            )}
            {citation.source ? (
              <span className="text-xs text-muted-foreground">
                {citation.source.title} · v{citation.source.version}
              </span>
            ) : null}
          </div>
          {citation.quote ? (
            <blockquote className="m-0 border-l-[3px] border-primary pl-3 text-sm italic leading-relaxed text-muted-foreground">
              {citation.quote}
            </blockquote>
          ) : null}
          {citation.issues.length > 0 ? (
            <p className="m-0 text-xs leading-relaxed text-muted-foreground">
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
