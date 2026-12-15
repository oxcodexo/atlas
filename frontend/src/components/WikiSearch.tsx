import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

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
  SENSITIVITY_CLASS,
  courseDescription,
  formatLabel,
  kindLabel,
  sensitivityLabel,
} from "../sources";
import {
  WIKI_ORIGIN_CLASS,
  WIKI_STATUSES,
  WIKI_STATUS_CLASS,
  WIKI_TYPES,
  originLabel,
  statusLabel,
  typeLabel,
  type WikiFilterKey,
} from "../wiki";

type FilterValue<T extends string> = T | "all";

function filterValue<T extends string>(
  value: string | null,
  allowed: readonly T[],
): FilterValue<T> {
  return allowed.includes(value as T) ? (value as T) : "all";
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
          <mark key={index}>{part}</mark>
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
    <article
      className="panel search-result source-result"
      data-testid={`wiki-search-source-${id}`}
    >
      <div className="search-result-main">
        <div>
          <div className="source-card-heading">
            <Link
              to={result.citation_anchor}
              className="source-title"
              data-testid={`wiki-search-source-link-${id}`}
            >
              {result.source.title}
            </Link>
            <span
              className="badge neutral"
              data-testid={`wiki-search-source-kind-${id}`}
            >
              {kindLabel(t, result.source.kind)}
            </span>
            <span
              className="badge neutral"
              data-testid={`wiki-search-source-format-${id}`}
            >
              {formatLabel(t, result.source.format)}
            </span>
            <span
              className={`badge ${SENSITIVITY_CLASS[result.source.sensitivity]}`}
              data-testid={`wiki-search-source-sensitivity-${id}`}
            >
              {sensitivityLabel(t, result.source.sensitivity)}
            </span>
            <span
              className="badge neutral"
              data-testid={`wiki-search-source-page-${id}`}
            >
              {t("wiki.search.page", {
                number: formatNumber(result.page, i18n.language),
              })}
            </span>
          </div>
          <p className="muted source-meta">
            {courseDescription(t, result.source.course)}
            {" · "}
            {result.source.filename}
            {" · v"}
            {formatNumber(result.source.version, i18n.language)}
          </p>
          <p
            className="search-snippet"
            data-testid={`wiki-search-source-snippet-${id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
        </div>
        <Link
          className="ghost"
          to={result.citation_anchor}
          data-testid={`wiki-search-source-open-${id}`}
        >
          {t("wiki.search.openPassage")}
        </Link>
      </div>
    </article>
  );
}

function WikiResultCard({ result }: { result: HybridWikiSearchResult }) {
  const { t, i18n } = useTranslation();
  const firstCitation = result.evidence.find(
    (item) => item.citation_anchor !== null,
  );
  return (
    <article
      className="panel search-result wiki-result"
      data-testid={`wiki-search-wiki-${result.id}`}
    >
      <div className="search-result-main">
        <div>
          <div className="source-card-heading">
            <Link
              to={result.citation_anchor}
              className="source-title"
              data-testid={`wiki-search-wiki-link-${result.id}`}
            >
              {result.title}
            </Link>
            <span
              className={`badge ${WIKI_STATUS_CLASS[result.status]}`}
              data-testid={`wiki-search-wiki-status-${result.id}`}
            >
              {statusLabel(t, result.status)}
            </span>
            <span
              className="badge neutral"
              data-testid={`wiki-search-wiki-type-${result.id}`}
            >
              {typeLabel(t, result.type)}
            </span>
            <span
              className={`badge ${WIKI_ORIGIN_CLASS[result.origin]}`}
              data-testid={`wiki-search-wiki-origin-${result.id}`}
            >
              {originLabel(t, result.origin)}
            </span>
            {result.ai_generated ? (
              <span className="badge pending">{t("wiki.badge.ai")}</span>
            ) : null}
          </div>
          <p className="muted source-meta">
            {courseDescription(t, result.course)}
            {" · "}
            {result.path}
          </p>
          <p
            className="search-snippet"
            data-testid={`wiki-search-wiki-snippet-${result.id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
          <p
            className="muted source-meta"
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
                  data-testid={`wiki-search-wiki-evidence-link-${result.id}`}
                >
                  {t("wiki.search.openEvidence")}
                </Link>
              </>
            ) : null}
          </p>
        </div>
        <Link
          className="ghost"
          to={result.citation_anchor}
          data-testid={`wiki-search-wiki-open-${result.id}`}
        >
          {t("wiki.search.openPage")}
        </Link>
      </div>
    </article>
  );
}

function BrowseResults({ pages }: { pages: WikiPageSummary[] }) {
  const { t } = useTranslation();
  return (
    <ul className="wiki-results" data-testid="wiki-results">
      {pages.map((page) => (
        <li key={page.id} data-testid={`wiki-result-${page.id}`}>
          <div className="wiki-result-heading">
            <Link to={`/wiki/${encodeURIComponent(page.id)}`}>
              <strong>{page.title}</strong>
            </Link>
            <div className="badges">
              <span className="badge neutral">{typeLabel(t, page.type)}</span>
              <span className={`badge ${WIKI_ORIGIN_CLASS[page.origin]}`}>
                {originLabel(t, page.origin)}
              </span>
              <span className={`badge ${WIKI_STATUS_CLASS[page.status]}`}>
                {statusLabel(t, page.status)}
              </span>
              {page.ai_generated ? (
                <span className="badge pending">{t("wiki.badge.ai")}</span>
              ) : null}
            </div>
          </div>
          <p className="muted wiki-result-meta">
            {page.course.toUpperCase()} · {page.path}
          </p>
          {page.snippet ? <p>{page.snippet}</p> : null}
        </li>
      ))}
    </ul>
  );
}

export function WikiSearch() {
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

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = new URLSearchParams(searchParams);
    const trimmed = term.trim();
    if (trimmed) {
      next.set("q", trimmed);
    } else {
      next.delete("q");
    }
    setSearchParams(next);
  }

  function updateFilter(key: WikiFilterKey, value: string) {
    const next = new URLSearchParams(searchParams);
    if (value === "all") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setSearchParams(next);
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

  return (
    <article className="panel wiki-browser" data-testid="wiki-search-panel">
      <div className="panel-heading">
        <h2>{t("wiki.search.title")}</h2>
        {!query ? (
          <span className="muted">
            {t("wiki.search.signedInAs", { username: user?.username ?? "" })}
          </span>
        ) : null}
      </div>
      <p className="muted">{t("wiki.search.lead")}</p>
      <form className="wiki-search" onSubmit={handleSubmit}>
        <label className="form-span">
          {t("wiki.search.query")}
          <input
            type="search"
            data-testid="wiki-search"
            value={term}
            maxLength={200}
            placeholder={t("wiki.search.queryPlaceholder")}
            onChange={(event) => setTerm(event.target.value)}
          />
        </label>
        <label>
          {t("wiki.search.course")}
          <select
            data-testid="wiki-search-course"
            value={course}
            onChange={(event) => updateFilter("course", event.target.value)}
          >
            <option value="all">{t("wiki.search.allCourses")}</option>
            {COURSE_CODES.map((item) => (
              <option key={item} value={item}>
                {courseDescription(t, item)}
              </option>
            ))}
          </select>
        </label>
        {query ? (
          <>
            <label>
              {t("wiki.search.kind")}
              <select
                data-testid="wiki-search-kind"
                value={kind}
                onChange={(event) => updateFilter("kind", event.target.value)}
              >
                <option value="all">{t("wiki.search.allKinds")}</option>
                {KINDS.map((item) => (
                  <option key={item} value={item}>
                    {kindLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("wiki.search.format")}
              <select
                data-testid="wiki-search-format"
                value={format}
                onChange={(event) => updateFilter("format", event.target.value)}
              >
                <option value="all">{t("wiki.search.allFormats")}</option>
                {FORMATS.map((item) => (
                  <option key={item} value={item}>
                    {formatLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
          </>
        ) : (
          <>
            <label>
              {t("wiki.search.type")}
              <select
                data-testid="wiki-search-type"
                value={type}
                onChange={(event) => updateFilter("type", event.target.value)}
              >
                <option value="all">{t("wiki.search.allTypes")}</option>
                {WIKI_TYPES.map((item) => (
                  <option key={item} value={item}>
                    {typeLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("wiki.search.status")}
              <select
                data-testid="wiki-search-status"
                value={status}
                onChange={(event) => updateFilter("status", event.target.value)}
              >
                <option value="all">{t("wiki.search.allStatuses")}</option>
                {WIKI_STATUSES.map((item) => (
                  <option key={item} value={item}>
                    {statusLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        <div className="form-span form-actions">
          <button
            type="submit"
            className="primary"
            data-testid="wiki-search-submit"
            disabled={loading}
          >
            {loading ? t("wiki.search.searching") : t("wiki.search.submit")}
          </button>
        </div>
      </form>

      {query ? (
        <>
          {error ? (
            <p
              className="form-error"
              role="alert"
              data-testid="wiki-search-error"
            >
              {error}
            </p>
          ) : null}
          {!loading && response?.degraded ? (
            <article className="panel note" data-testid="wiki-search-degraded">
              <p className="muted">{degradedMessage}</p>
            </article>
          ) : null}
          {loading ? (
            <p className="muted" data-testid="wiki-search-loading">
              {t("wiki.search.searching")}
            </p>
          ) : null}
          {!loading && !error && response && results.length === 0 ? (
            <article className="panel note" data-testid="wiki-search-empty">
              <p className="muted">{t("wiki.search.empty")}</p>
            </article>
          ) : null}
          {!loading && response && results.length > 0 ? (
            <div className="search-results">
              <section
                className="search-group"
                data-testid="wiki-search-wiki-group"
                aria-labelledby="wiki-search-wiki-heading"
              >
                <h2 id="wiki-search-wiki-heading">
                  {t("wiki.search.wikiGroup")}
                  <span className="badge neutral">{wikiResults.length}</span>
                </h2>
                {wikiResults.length === 0 ? (
                  <p
                    className="muted"
                    data-testid="wiki-search-wiki-empty"
                  >
                    {t("wiki.search.wikiGroupEmpty")}
                  </p>
                ) : (
                  <div className="search-results">
                    {wikiResults.map((result) => (
                      <WikiResultCard key={result.result_id} result={result} />
                    ))}
                  </div>
                )}
              </section>
              <section
                className="search-group"
                data-testid="wiki-search-source-group"
                aria-labelledby="wiki-search-source-heading"
              >
                <h2 id="wiki-search-source-heading">
                  {t("wiki.search.sourceGroup")}
                  <span className="badge neutral">{sourceResults.length}</span>
                </h2>
                {sourceResults.length === 0 ? (
                  <p
                    className="muted"
                    data-testid="wiki-search-source-empty"
                  >
                    {t("wiki.search.sourceGroupEmpty")}
                  </p>
                ) : (
                  <div className="search-results">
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
        </>
      ) : (
        <section data-testid="wiki-search-browse">
          <h3>{t("wiki.search.browseTitle")}</h3>
          {error ? (
            <p
              className="form-error"
              role="alert"
              data-testid="wiki-search-error"
            >
              {error}
            </p>
          ) : null}
          {loading ? (
            <p className="muted" data-testid="wiki-search-loading">
              {t("wiki.search.browseLoading")}
            </p>
          ) : null}
          {!loading && !error && pages.length === 0 ? (
            <p className="muted" data-testid="wiki-search-browse-empty">
              {t("wiki.search.browseEmpty")}
            </p>
          ) : null}
          {!loading && pages.length > 0 ? <BrowseResults pages={pages} /> : null}
        </section>
      )}
    </article>
  );
}
