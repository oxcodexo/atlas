import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  ChevronDown,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

import { getWikiLint, type WikiLintReport } from "../api";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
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
      ? "border-destructive/30"
      : hasWarnings
        ? "border-warning/40"
        : "border-border";
  const iconClasses = !hasLint
    ? "bg-muted text-muted-foreground"
    : hasErrors
      ? "bg-destructive-soft text-destructive"
      : hasWarnings
        ? "bg-warning-soft text-warning"
        : "bg-success-soft text-success";

  return (
    <Card
      className={cn("grid gap-3 p-4", tone)}
      data-testid="wiki-lint"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className={cn(
              "mt-0.5 grid size-8 shrink-0 place-items-center rounded-full",
              iconClasses,
            )}
            aria-hidden="true"
          >
            {!hasLint ? (
              loading ? (
                <Loader2 className="size-4 animate-spin" />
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
              <h2 className="m-0 text-sm font-semibold text-foreground">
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
                className="m-0 text-xs text-muted-foreground"
                data-testid="wiki-lint-loading"
                role="status"
              >
                {t("wiki.lint.loading")}
              </p>
            ) : null}

            {lint ? (
              <p
                className="m-0 text-xs leading-relaxed text-muted-foreground"
                data-testid="wiki-lint-summary"
              >
                {t("wiki.lint.summary", {
                  errors: lint.counts.error,
                  warnings: lint.counts.warning,
                })}
                {" · "}
                {formatDate(lint.checked_at, i18n.language)}
              </p>
            ) : null}

            {lint && !hasFindings ? (
              <p
                className="m-0 text-xs text-muted-foreground"
                data-testid="wiki-lint-clean"
              >
                {t("wiki.lint.clean")}
              </p>
            ) : null}
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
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
                  "transition-transform",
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
              className={cn(loading && "animate-spin")}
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
          className="border-t border-border pt-3"
          data-testid="wiki-lint-details"
        >
          <ul
            className="m-0 grid max-h-80 list-none gap-2 overflow-y-auto p-0"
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
                    "grid gap-1 rounded-lg border-l-4 bg-background/60 px-3 py-2",
                    severity.border,
                  )}
                  data-testid={`wiki-lint-finding-${index}`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={severity.badge}>
                      {t(`wiki.lint.severity.${finding.severity}`)}
                    </Badge>
                    <strong className="text-sm font-semibold text-foreground">
                      {translateLintCode(t, finding.code)}
                    </strong>
                    {finding.page_id ? (
                      <Link
                        to={`/wiki/${encodeURIComponent(finding.page_id)}`}
                        className="text-xs font-medium text-primary underline-offset-4 hover:underline"
                        data-testid={`wiki-lint-finding-link-${index}`}
                      >
                        {finding.page_id}
                      </Link>
                    ) : finding.path ? (
                      <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                        {finding.path}
                      </code>
                    ) : null}
                  </div>
                  <p className="m-0 text-xs leading-relaxed text-muted-foreground">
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
