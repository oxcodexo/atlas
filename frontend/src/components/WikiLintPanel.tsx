import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  ChevronDown,
  LoaderCircle,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

import { getWikiLint, type WikiLintReport } from "../api";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { hintClass, textLinkClass } from "../lib/styles";
import { cn } from "../lib/utils";
import { translateLintCode } from "../wiki";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { ErrorState } from "./ui/state";

export function WikiLintPanel() {
  const { t, i18n } = useTranslation();
  const [lint, setLint] = useState<WikiLintReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const loadLint = useCallback(async () => {
    setLoading(true);
    try {
      const report = await getWikiLint();
      setLint(report);
      if (report.findings.length === 0) {
        setExpanded(false);
      }
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.lint.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadLint();
  }, [loadLint]);

  const hasLint = lint !== null;
  const hasErrors = (lint?.counts.error ?? 0) > 0;
  const hasWarnings = (lint?.counts.warning ?? 0) > 0;
  const hasFindings = (lint?.findings.length ?? 0) > 0;
  const tone = !hasLint
    ? "border-border"
    : hasErrors
      ? "border-destructive/30 border-l-destructive"
      : hasWarnings
        ? "border-warning/40 border-l-warning"
        : "border-success/30 border-l-success";
  const iconClasses = !hasLint
    ? "bg-muted text-muted-foreground"
    : hasErrors
      ? "bg-destructive-soft text-destructive"
      : hasWarnings
        ? "bg-warning-soft text-warning"
        : "bg-success-soft text-success";

  return (
    <Card
      role="region"
      aria-labelledby="wiki-lint-title"
      className={cn("grid min-w-0 gap-3 border-l-4 p-4 sm:p-5", tone)}
      data-testid="wiki-lint"
    >
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          <span
            className={cn(
              "mt-0.5 grid size-9 shrink-0 place-items-center rounded-lg ring-1 ring-inset ring-current/15",
              iconClasses,
            )}
            aria-hidden="true"
          >
            {!hasLint ? (
              loading ? (
                <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" />
              ) : (
                <ShieldAlert className="size-4" />
              )
            ) : hasErrors || hasWarnings ? (
              <ShieldAlert className="size-4" />
            ) : (
              <ShieldCheck className="size-4" />
            )}
          </span>
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2
                id="wiki-lint-title"
                className="m-0 text-sm font-bold leading-tight tracking-[-0.015em] text-foreground"
              >
                {t("wiki.lint.title")}
              </h2>
              {lint ? (
                <Badge
                  variant={
                    hasErrors
                      ? "destructive"
                      : hasWarnings
                        ? "warning"
                        : "success"
                  }
                  data-testid="wiki-lint-status"
                >
                  {hasFindings
                    ? t("wiki.lint.summary", {
                        errors: lint.counts.error,
                        warnings: lint.counts.warning,
                      })
                    : t("wiki.lint.clean")}
                </Badge>
              ) : null}
            </div>

            {loading && !lint ? (
              <p
                className={hintClass}
                data-testid="wiki-lint-loading"
                role="status"
              >
                {t("wiki.lint.loading")}
              </p>
            ) : null}

            {lint ? (
              <p className={hintClass} data-testid="wiki-lint-summary">
                {t("wiki.lint.summary", {
                  errors: lint.counts.error,
                  warnings: lint.counts.warning,
                })}
                {" · "}
                {formatDate(lint.checked_at, i18n.language)}
              </p>
            ) : null}

            {lint && !hasFindings ? (
              <p className={hintClass} data-testid="wiki-lint-clean">
                {t("wiki.lint.clean")}
              </p>
            ) : null}
          </div>
        </div>

        <div className="flex w-full min-w-0 flex-wrap items-center gap-2 sm:w-auto sm:shrink-0">
          {lint && hasFindings ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-expanded={expanded}
              aria-controls={expanded ? "wiki-lint-details" : undefined}
              data-testid="wiki-lint-toggle"
              onClick={() => setExpanded((value) => !value)}
            >
              {expanded
                ? t("wiki.lint.hideDetails")
                : t("wiki.lint.showDetails")}
              <ChevronDown
                className={cn(
                  "transition-transform motion-reduce:transition-none",
                  expanded && "rotate-180",
                )}
                aria-hidden="true"
              />
            </Button>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="wiki-lint-run"
            disabled={loading}
            aria-busy={loading}
            onClick={() => void loadLint()}
          >
            <RefreshCw
              className={cn(
                loading && "animate-spin motion-reduce:animate-none",
              )}
              aria-hidden="true"
            />
            {t("wiki.lint.run")}
          </Button>
        </div>
      </div>

      {error ? (
        <ErrorState message={error} testId="wiki-lint-error" />
      ) : null}

      {lint && hasFindings && expanded ? (
        <div
          id="wiki-lint-details"
          className="min-w-0 border-t border-border pt-3"
          data-testid="wiki-lint-details"
        >
          <ul
            className="m-0 grid max-h-80 list-none gap-2 overflow-y-auto p-0 pr-1"
            data-testid="wiki-lint-findings"
          >
            {lint.findings.slice(0, 12).map((finding, index) => {
              const severity =
                finding.severity === "error"
                  ? {
                      badge: "destructive" as const,
                      border: "border-l-destructive",
                    }
                  : {
                      badge: "warning" as const,
                      border: "border-l-warning",
                    };
              return (
                <li
                  key={`${finding.code}-${finding.path ?? finding.page_id ?? ""}-${index}`}
                  className={cn(
                    "grid min-w-0 gap-1 rounded-lg border border-border/70 border-l-4 bg-card px-3 py-2",
                    severity.border,
                  )}
                  data-testid={`wiki-lint-finding-${index}`}
                >
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <Badge variant={severity.badge}>
                      {t(`wiki.lint.severity.${finding.severity}`)}
                    </Badge>
                    <strong className="text-sm font-semibold text-foreground">
                      {translateLintCode(t, finding.code)}
                    </strong>
                    {finding.page_id ? (
                      <Link
                        to={`/wiki/${encodeURIComponent(finding.page_id)}`}
                        className={cn(textLinkClass, "break-all")}
                        data-testid={`wiki-lint-finding-link-${index}`}
                      >
                        {finding.page_id}
                      </Link>
                    ) : finding.path ? (
                      <code className="max-w-full break-all rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                        {finding.path}
                      </code>
                    ) : null}
                  </div>
                  <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
                    {finding.message}
                  </p>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </Card>
  );
}
