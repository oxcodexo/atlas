import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { Search, SearchX, TriangleAlert, X } from "lucide-react";

import {
  listWikiPages,
  searchHybrid,
  type HybridSearchResponse,
  type HybridSourceSearchResult,
  type HybridWikiSearchResult,
  type WikiPageSummary,
} from "../api";
import { useAuth } from "../auth";
import { translateApiError, translateCode } from "../errors";
import { formatNumber } from "../format";
import {
  COURSE_CODES,
  FORMATS,
  KINDS,
  courseDescription,
  formatLabel,
  kindLabel,
  sensitivityBadgeVariant,
  sensitivityLabel,
} from "../sources";
import {
  WIKI_BROWSE_ONLY_KEYS,
  WIKI_SEARCH_ONLY_KEYS,
  WIKI_STATUSES,
  WIKI_TYPES,
  originBadgeVariant,
  originLabel,
  statusBadgeVariant,
  statusLabel,
  typeLabel,
  type WikiFilterKey,
} from "../wiki";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { NativeSelect } from "./ui/native-select";
import { Notice } from "./ui/notice";
import { EmptyState, ErrorState, LoadingState } from "./ui/state";
import { hintClass, mutedClass, sectionTitleClass } from "../lib/styles";
import { cn } from "../lib/utils";

type FilterValue<T extends string> = T | "all";

function filterValue<T extends string>(
  value: string | null,
  allowed: readonly T[],
): FilterValue<T> {
  return allowed.includes(value as T) ? (value as T) : "all";
}

function FilterSelect({
  label,
  testId,
  value,
  onChange,
  children,
}: {
  label: string;
  testId: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}) {
  return (
    <div className="grid min-w-0 gap-1.5">
      <Label
        htmlFor={`${testId}-select`}
        className="text-xs font-semibold text-muted-foreground"
      >
        {label}
      </Label>
      <NativeSelect
        id={`${testId}-select`}
        data-testid={testId}
        className="min-w-0"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {children}
      </NativeSelect>
    </div>
  );
}

function HighlightedSnippet({ snippet }: { snippet: string }) {
  let highlighted = false;
  return (
    <>
      {snippet.split(/(<mark>|<\/mark>)/g).map((part, index) => {
        if (part === "<mark>") {
          highlighted = true;
          return null;
        }
        if (part === "</mark>") {
          highlighted = false;
          return null;
        }
        return highlighted ? (
          <mark
            key={index}
            className="rounded-sm bg-highlight px-0.5 text-foreground"
          >
            {part}
          </mark>
        ) : (
          <span key={index}>{part}</span>
        );
      })}
    </>
  );
}

function SourceResultCard({ result }: { result: HybridSourceSearchResult }) {
  const { t, i18n } = useTranslation();
  const id = result.chunk_id;
  return (
    <Card
      className="min-w-0 p-4 transition-colors hover:border-primary/35 sm:p-5"
      data-testid={`wiki-search-source-${id}`}
    >
      <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Link
              to={result.citation_anchor}
              className="min-w-0 break-words rounded-sm text-base font-semibold text-foreground underline-offset-4 transition-colors [overflow-wrap:anywhere] hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
              data-testid={`wiki-search-source-link-${id}`}
            >
              {result.source.title}
            </Link>
            <Badge
              variant="outline"
              data-testid={`wiki-search-source-kind-${id}`}
            >
              {kindLabel(t, result.source.kind)}
            </Badge>
            <Badge
              variant="outline"
              data-testid={`wiki-search-source-format-${id}`}
            >
              {formatLabel(t, result.source.format)}
            </Badge>
            <Badge
              variant={sensitivityBadgeVariant(result.source.sensitivity)}
              data-testid={`wiki-search-source-sensitivity-${id}`}
            >
              {sensitivityLabel(t, result.source.sensitivity)}
            </Badge>
            <Badge
              variant="muted"
              data-testid={`wiki-search-source-page-${id}`}
            >
              {t("wiki.search.page", {
                number: formatNumber(result.page, i18n.language),
              })}
            </Badge>
          </div>
          <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
            {courseDescription(t, result.source.course)}
            {" · "}
            {result.source.filename}
            {" · v"}
            {formatNumber(result.source.version, i18n.language)}
          </p>
          <p
            className="m-0 whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]"
            data-testid={`wiki-search-source-snippet-${id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
        </div>
        <Button
          asChild
          variant="outline"
          size="sm"
          className="shrink-0 self-start"
        >
          <Link
            to={result.citation_anchor}
            data-testid={`wiki-search-source-open-${id}`}
            className="rounded-md"
          >
            {t("wiki.search.openPassage")}
          </Link>
        </Button>
      </div>
    </Card>
  );
}

function WikiResultCard({ result }: { result: HybridWikiSearchResult }) {
  const { t, i18n } = useTranslation();
  const firstCitation = result.evidence.find(
    (item) => item.citation_anchor !== null,
  );
  return (
    <Card
      className="min-w-0 p-4 transition-colors hover:border-primary/35 sm:p-5"
      data-testid={`wiki-search-wiki-${result.id}`}
    >
      <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Link
              to={result.citation_anchor}
              className="min-w-0 break-words rounded-sm text-base font-semibold text-foreground underline-offset-4 transition-colors [overflow-wrap:anywhere] hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
              data-testid={`wiki-search-wiki-link-${result.id}`}
            >
              {result.title}
            </Link>
            <Badge
              variant={statusBadgeVariant(result.status)}
              data-testid={`wiki-search-wiki-status-${result.id}`}
            >
              {statusLabel(t, result.status)}
            </Badge>
            <Badge
              variant="outline"
              data-testid={`wiki-search-wiki-type-${result.id}`}
            >
              {typeLabel(t, result.type)}
            </Badge>
            <Badge
              variant={originBadgeVariant(result.origin)}
              data-testid={`wiki-search-wiki-origin-${result.id}`}
            >
              {originLabel(t, result.origin)}
            </Badge>
            {result.ai_generated ? (
              <Badge variant="warning">{t("wiki.badge.ai")}</Badge>
            ) : null}
          </div>
          <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
            {courseDescription(t, result.course)}
            {" · "}
            {result.path}
          </p>
          <p
            className="m-0 whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]"
            data-testid={`wiki-search-wiki-snippet-${result.id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
          <p
            className="m-0 break-words text-xs leading-relaxed text-muted-foreground"
            data-testid={`wiki-search-wiki-evidence-${result.id}`}
          >
            {t("wiki.search.evidence", {
              count: result.evidence.length,
              formatted: formatNumber(result.evidence.length, i18n.language),
            })}
            {firstCitation?.citation_anchor ? (
              <>
                {" · "}
                <Link
                  to={firstCitation.citation_anchor}
                  className="rounded-sm text-xs font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
                  data-testid={`wiki-search-wiki-evidence-link-${result.id}`}
                >
                  {t("wiki.search.openEvidence")}
                </Link>
              </>
            ) : null}
          </p>
        </div>
        <Button
          asChild
          variant="outline"
          size="sm"
          className="shrink-0 self-start"
        >
          <Link
            to={result.citation_anchor}
            data-testid={`wiki-search-wiki-open-${result.id}`}
            className="rounded-md"
          >
            {t("wiki.search.openPage")}
          </Link>
        </Button>
      </div>
    </Card>
  );
}

function BrowseResults({ pages }: { pages: WikiPageSummary[] }) {
  const { t } = useTranslation();
  return (
    <ul
      className="m-0 grid list-none gap-3 p-0 md:grid-cols-2"
      data-testid="wiki-results"
    >
      {pages.map((page) => (
        <li key={page.id} className="min-w-0">
          <Card
            className="h-full min-w-0 p-4 transition-colors hover:border-primary/35"
            data-testid={`wiki-result-${page.id}`}
          >
            <div className="min-w-0 space-y-2">
              <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
                <Link
                  to={`/wiki/${encodeURIComponent(page.id)}`}
                  className="min-w-0 break-words rounded-sm text-base font-semibold text-foreground underline-offset-4 transition-colors [overflow-wrap:anywhere] hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
                >
                  <strong>{page.title}</strong>
                </Link>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline">{typeLabel(t, page.type)}</Badge>
                  <Badge variant={originBadgeVariant(page.origin)}>
                    {originLabel(t, page.origin)}
                  </Badge>
                  <Badge variant={statusBadgeVariant(page.status)}>
                    {statusLabel(t, page.status)}
                  </Badge>
                  {page.ai_generated ? (
                    <Badge variant="warning">{t("wiki.badge.ai")}</Badge>
                  ) : null}
                </div>
              </div>
              <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
                {page.course.toUpperCase()} · {page.path}
              </p>
              {page.snippet ? (
                <p className="m-0 break-words text-sm leading-relaxed text-foreground [overflow-wrap:anywhere]">
                  {page.snippet}
                </p>
              ) : null}
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}

export function WikiSearch({ statusPanel }: { statusPanel: ReactNode }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get("q")?.trim() ?? "";
  const course = filterValue(searchParams.get("course"), COURSE_CODES);
  const kind = filterValue(searchParams.get("kind"), KINDS);
  const format = filterValue(searchParams.get("format"), FORMATS);
  const type = filterValue(searchParams.get("type"), WIKI_TYPES);
  const status = filterValue(searchParams.get("status"), WIKI_STATUSES);

  const [term, setTerm] = useState(query);
  const [response, setResponse] = useState<HybridSearchResponse | null>(null);
  const [pages, setPages] = useState<WikiPageSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setTerm(query);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setResponse(null);

    if (!query) {
      listWikiPages({ course, type, status })
        .then((body) => {
          if (!cancelled) {
            setPages(body.items);
          }
        })
        .catch((caught: unknown) => {
          if (!cancelled) {
            setPages([]);
            setError(translateApiError(caught, t, "wiki.loadFailed"));
          }
        })
        .finally(() => {
          if (!cancelled) {
            setLoading(false);
          }
        });
      return () => {
        cancelled = true;
      };
    }

    searchHybrid({ q: query, course, kind, format })
      .then((body) => {
        if (!cancelled) {
          setResponse(body);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setResponse(null);
          setError(translateApiError(caught, t, "wiki.search.loadFailed"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [course, format, kind, query, status, t, type]);

  function updateSearchParams(mutate: (params: URLSearchParams) => void) {
    // Read the live URL instead of the render-time search params: a filter
    // change can arrive before the previous navigation re-renders.
    const next = new URLSearchParams(window.location.search);
    mutate(next);
    setSearchParams(next);
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = term.trim();
    updateSearchParams((next) => {
      if (trimmed) {
        next.set("q", trimmed);
        for (const key of WIKI_BROWSE_ONLY_KEYS) {
          next.delete(key);
        }
      } else {
        next.delete("q");
        for (const key of WIKI_SEARCH_ONLY_KEYS) {
          next.delete(key);
        }
      }
    });
  }

  function updateFilter(key: WikiFilterKey, value: string) {
    updateSearchParams((next) => {
      if (value === "all") {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    });
  }

  function clearFilters() {
    updateSearchParams((next) => {
      next.delete("course");
      for (const key of query ? WIKI_SEARCH_ONLY_KEYS : WIKI_BROWSE_ONLY_KEYS) {
        next.delete(key);
      }
    });
    searchInputRef.current?.focus();
  }

  const results = response?.items ?? [];
  const wikiResults = results.filter(
    (item): item is HybridWikiSearchResult => item.result_type === "wiki",
  );
  const sourceResults = results.filter(
    (item): item is HybridSourceSearchResult => item.result_type === "source",
  );
  const degradedMessage = response?.degraded
    ? translateCode(
        response.degraded_error?.code ?? response.degraded_reason,
        response.degraded_error?.details,
        response.degraded_error?.message ?? t("wiki.search.degraded"),
        t,
      )
    : "";
  const hasActiveFilters = query
    ? course !== "all" || kind !== "all" || format !== "all"
    : course !== "all" || type !== "all" || status !== "all";
  const searching = loading && query !== "";

  return (
    <div className="grid min-w-0 gap-4" data-testid="wiki-search-panel">
      <Card className="min-w-0 overflow-hidden border-primary/25 bg-gradient-to-br from-primary/10 via-card to-card p-5 shadow-[var(--shadow-card)] sm:p-6">
        <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0 max-w-3xl flex-1 space-y-1.5">
            <h2 className={cn(sectionTitleClass, "text-lg")}>
              {t("wiki.search.title")}
            </h2>
            <p className={mutedClass}>{t("wiki.search.lead")}</p>
          </div>
          {hasActiveFilters ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="shrink-0 self-start"
              data-testid="wiki-search-clear-filters"
              onClick={clearFilters}
            >
              <X aria-hidden="true" />
              {t("wiki.search.clearFilters")}
            </Button>
          ) : null}
        </div>

        <form
          className="mt-5 grid min-w-0 gap-4"
          role="search"
          aria-label={t("wiki.search.title")}
          onSubmit={handleSubmit}
        >
          <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
            <div className="relative min-w-0 flex-1">
              <Search
                className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Label htmlFor="wiki-search-input" className="sr-only">
                {t("wiki.search.query")}
              </Label>
              <Input
                ref={searchInputRef}
                id="wiki-search-input"
                name="q"
                type="search"
                data-testid="wiki-search"
                value={term}
                maxLength={200}
                placeholder={t("wiki.search.queryPlaceholder")}
                autoComplete="off"
                enterKeyHint="search"
                className="h-12 min-w-0 pl-11 text-base shadow-none"
                onChange={(event) => setTerm(event.target.value)}
              />
            </div>
            <Button
              type="submit"
              size="lg"
              className="h-12 shrink-0 px-6"
              data-testid="wiki-search-submit"
              disabled={searching}
              aria-busy={searching}
            >
              {searching ? t("wiki.search.searching") : t("wiki.search.submit")}
            </Button>
          </div>

          <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <FilterSelect
              label={t("wiki.search.course")}
              testId="wiki-search-course"
              value={course}
              onChange={(value) => updateFilter("course", value)}
            >
              <option value="all">{t("wiki.search.allCourses")}</option>
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </FilterSelect>

            {query ? (
              <>
                <FilterSelect
                  label={t("wiki.search.kind")}
                  testId="wiki-search-kind"
                  value={kind}
                  onChange={(value) => updateFilter("kind", value)}
                >
                  <option value="all">{t("wiki.search.allKinds")}</option>
                  {KINDS.map((item) => (
                    <option key={item} value={item}>
                      {kindLabel(t, item)}
                    </option>
                  ))}
                </FilterSelect>
                <FilterSelect
                  label={t("wiki.search.format")}
                  testId="wiki-search-format"
                  value={format}
                  onChange={(value) => updateFilter("format", value)}
                >
                  <option value="all">{t("wiki.search.allFormats")}</option>
                  {FORMATS.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(t, item)}
                    </option>
                  ))}
                </FilterSelect>
              </>
            ) : (
              <>
                <FilterSelect
                  label={t("wiki.search.type")}
                  testId="wiki-search-type"
                  value={type}
                  onChange={(value) => updateFilter("type", value)}
                >
                  <option value="all">{t("wiki.search.allTypes")}</option>
                  {WIKI_TYPES.map((item) => (
                    <option key={item} value={item}>
                      {typeLabel(t, item)}
                    </option>
                  ))}
                </FilterSelect>
                <FilterSelect
                  label={t("wiki.search.status")}
                  testId="wiki-search-status"
                  value={status}
                  onChange={(value) => updateFilter("status", value)}
                >
                  <option value="all">{t("wiki.search.allStatuses")}</option>
                  {WIKI_STATUSES.map((item) => (
                    <option key={item} value={item}>
                      {statusLabel(t, item)}
                    </option>
                  ))}
                </FilterSelect>
              </>
            )}

          </div>
        </form>
      </Card>

      {statusPanel}

      {query ? (
        <div className="grid min-w-0 gap-4">
          {error ? (
            <ErrorState message={error} testId="wiki-search-error" />
          ) : null}
          {!loading && response?.degraded ? (
            <Notice
              variant="warning"
              role="status"
              testId="wiki-search-degraded"
              icon={TriangleAlert}
            >
              {degradedMessage}
            </Notice>
          ) : null}
          {loading ? (
            <LoadingState
              label={t("wiki.search.searching")}
              testId="wiki-search-loading"
            />
          ) : null}
          {!loading && !error && response && results.length === 0 ? (
            <EmptyState
              title={t("wiki.search.emptyTitle")}
              description={t("wiki.search.empty")}
              icon={SearchX}
              testId="wiki-search-empty"
            />
          ) : null}
          {!loading && !error && response && results.length > 0 ? (
            <div className="grid min-w-0 gap-4 xl:grid-cols-2 xl:items-start">
              <section
                className="grid min-w-0 content-start gap-3"
                data-testid="wiki-search-wiki-group"
                aria-labelledby="wiki-search-wiki-heading"
              >
                <h2
                  id="wiki-search-wiki-heading"
                  className={cn(sectionTitleClass, "flex flex-wrap items-center gap-2")}
                >
                  {t("wiki.search.wikiGroup")}
                  <Badge variant="muted">{wikiResults.length}</Badge>
                </h2>
                {wikiResults.length === 0 ? (
                  <p
                    className="m-0 min-w-0 rounded-lg border border-dashed border-border bg-card px-4 py-6 text-center text-sm text-muted-foreground"
                    data-testid="wiki-search-wiki-empty"
                  >
                    {t("wiki.search.wikiGroupEmpty")}
                  </p>
                ) : (
                  <div className="grid min-w-0 gap-3">
                    {wikiResults.map((result) => (
                      <WikiResultCard key={result.result_id} result={result} />
                    ))}
                  </div>
                )}
              </section>
              <section
                className="grid min-w-0 content-start gap-3"
                data-testid="wiki-search-source-group"
                aria-labelledby="wiki-search-source-heading"
              >
                <h2
                  id="wiki-search-source-heading"
                  className={cn(sectionTitleClass, "flex flex-wrap items-center gap-2")}
                >
                  {t("wiki.search.sourceGroup")}
                  <Badge variant="muted">{sourceResults.length}</Badge>
                </h2>
                {sourceResults.length === 0 ? (
                  <p
                    className="m-0 min-w-0 rounded-lg border border-dashed border-border bg-card px-4 py-6 text-center text-sm text-muted-foreground"
                    data-testid="wiki-search-source-empty"
                  >
                    {t("wiki.search.sourceGroupEmpty")}
                  </p>
                ) : (
                  <div className="grid min-w-0 gap-3">
                    {sourceResults.map((result) => (
                      <SourceResultCard
                        key={result.result_id}
                        result={result}
                      />
                    ))}
                  </div>
                )}
              </section>
            </div>
          ) : null}
        </div>
      ) : (
        <Card className="min-w-0 p-5 sm:p-6" data-testid="wiki-search-browse">
          <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
            <h2 className={sectionTitleClass}>
              {t("wiki.search.browseTitle")}
            </h2>
            <span className={cn(hintClass, "break-words [overflow-wrap:anywhere]")}>
              {t("wiki.search.signedInAs", {
                username: user?.username ?? "",
              })}
            </span>
          </div>

          <div className="mt-4 grid min-w-0 gap-4">
            {error ? (
              <ErrorState message={error} testId="wiki-search-error" />
            ) : null}
            {loading ? (
              <LoadingState
                label={t("wiki.search.browseLoading")}
                testId="wiki-search-loading"
              />
            ) : null}
            {!loading && !error && pages.length === 0 ? (
              <EmptyState
                title={t("wiki.search.browseEmptyTitle")}
                description={t("wiki.search.browseEmpty")}
                icon={SearchX}
                testId="wiki-search-browse-empty"
                action={
                  hasActiveFilters ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      data-testid="wiki-search-browse-empty-clear"
                      onClick={clearFilters}
                    >
                      {t("wiki.search.clearFilters")}
                    </Button>
                  ) : undefined
                }
              />
            ) : null}
            {!loading && !error && pages.length > 0 ? (
              <BrowseResults pages={pages} />
            ) : null}
          </div>
        </Card>
      )}
    </div>
  );
}
