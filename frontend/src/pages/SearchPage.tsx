import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import {
  searchHybrid,
  type HybridSearchResponse,
  type HybridSourceSearchResult,
  type HybridWikiSearchResult,
} from "../api";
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
  WIKI_STATUS_CLASS,
  originLabel,
  statusLabel,
  typeLabel,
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
  return (
    <article
      className="panel search-result"
      data-testid={`search-result-${result.chunk_id}`}
    >
      <div className="search-result-main">
        <div>
          <div className="source-card-heading">
            <Link
              to={result.citation_anchor}
              className="source-title"
              data-testid={`search-result-link-${result.chunk_id}`}
            >
              {result.source.title}
            </Link>
            <span
              className="badge neutral"
              data-testid={`search-result-kind-${result.chunk_id}`}
            >
              {kindLabel(t, result.source.kind)}
            </span>
            <span
              className="badge neutral"
              data-testid={`search-result-format-${result.chunk_id}`}
            >
              {formatLabel(t, result.source.format)}
            </span>
            <span
              className={`badge ${SENSITIVITY_CLASS[result.source.sensitivity]}`}
              data-testid={`search-result-sensitivity-${result.chunk_id}`}
            >
              {sensitivityLabel(t, result.source.sensitivity)}
            </span>
            <span className="badge neutral">
              {t("search.page", {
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
            data-testid={`search-snippet-${result.chunk_id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
        </div>
        <Link
          className="ghost"
          to={result.citation_anchor}
          data-testid={`search-open-${result.chunk_id}`}
        >
          {t("search.open")}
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
      className="panel search-result"
      data-testid={`search-result-${result.id}`}
    >
      <div className="search-result-main">
        <div>
          <div className="source-card-heading">
            <Link
              to={result.citation_anchor}
              className="source-title"
              data-testid={`search-result-link-${result.id}`}
            >
              {result.title}
            </Link>
            <span
              className={`badge ${WIKI_STATUS_CLASS[result.status]}`}
              data-testid={`search-result-status-${result.id}`}
            >
              {statusLabel(t, result.status)}
            </span>
            <span className="badge neutral">{typeLabel(t, result.type)}</span>
            <span className={`badge ${WIKI_ORIGIN_CLASS[result.origin]}`}>
              {originLabel(t, result.origin)}
            </span>
          </div>
          <p className="muted source-meta">
            {courseDescription(t, result.course)}
            {" · "}
            {result.path}
          </p>
          <p
            className="search-snippet"
            data-testid={`search-snippet-${result.id}`}
          >
            <HighlightedSnippet snippet={result.snippet} />
          </p>
          {result.evidence.length > 0 ? (
            <p
              className="muted source-meta"
              data-testid={`search-evidence-${result.id}`}
            >
              {t("search.evidence", {
                count: formatNumber(result.evidence.length, i18n.language),
              })}
              {firstCitation?.citation_anchor ? (
                <>
                  {" · "}
                  <Link to={firstCitation.citation_anchor}>
                    {t("search.openEvidence")}
                  </Link>
                </>
              ) : null}
            </p>
          ) : null}
        </div>
        <Link
          className="ghost"
          to={result.citation_anchor}
          data-testid={`search-open-${result.id}`}
        >
          {t("search.openPage")}
        </Link>
      </div>
    </article>
  );
}

export function SearchPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get("q")?.trim() ?? "";
  const course = filterValue(searchParams.get("course"), COURSE_CODES);
  const kind = filterValue(searchParams.get("kind"), KINDS);
  const format = filterValue(searchParams.get("format"), FORMATS);

  const [term, setTerm] = useState(query);
  const [response, setResponse] = useState<HybridSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setTerm(query);
  }, [query]);

  useEffect(() => {
    if (!query) {
      setResponse(null);
      setError(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    searchHybrid({ q: query, course, kind, format })
      .then((body) => {
        if (cancelled) {
          return;
        }
        setResponse(body);
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(translateApiError(caught, t, "search.loadFailed"));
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
  }, [course, format, kind, query, t]);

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

  function updateFilter(key: string, value: string) {
    const next = new URLSearchParams(searchParams);
    if (value === "all") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setSearchParams(next);
  }

  const results = response?.items ?? null;

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("search.eyebrow")}</p>
          <h1>{t("search.title")}</h1>
          <p className="muted">{t("search.lead")}</p>
        </div>
      </header>

      <article className="panel">
        <form className="search-form" onSubmit={handleSubmit}>
          <label className="form-span">
            {t("search.query")}
            <input
              data-testid="search-query"
              type="search"
              value={term}
              maxLength={200}
              placeholder={t("search.queryPlaceholder")}
              onChange={(event) => setTerm(event.target.value)}
            />
          </label>
          <label>
            {t("search.course")}
            <select
              data-testid="search-course"
              value={course}
              onChange={(event) => updateFilter("course", event.target.value)}
            >
              <option value="all">{t("search.allCourses")}</option>
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("search.kind")}
            <select
              data-testid="search-kind"
              value={kind}
              onChange={(event) => updateFilter("kind", event.target.value)}
            >
              <option value="all">{t("search.allKinds")}</option>
              {KINDS.map((item) => (
                <option key={item} value={item}>
                  {kindLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("search.format")}
            <select
              data-testid="search-format"
              value={format}
              onChange={(event) => updateFilter("format", event.target.value)}
            >
              <option value="all">{t("search.allFormats")}</option>
              {FORMATS.map((item) => (
                <option key={item} value={item}>
                  {formatLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <div className="form-span form-actions">
            <button
              type="submit"
              className="primary"
              data-testid="search-submit"
              disabled={loading}
            >
              {loading ? t("search.searching") : t("search.submit")}
            </button>
          </div>
        </form>
      </article>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {response?.degraded ? (
        <article className="panel note" data-testid="search-degraded">
          <p className="muted">
            {translateCode(
              response.degraded_error?.code ?? response.degraded_reason,
              response.degraded_error?.details,
              response.degraded_error?.message ?? t("search.degraded"),
              t,
            )}
          </p>
        </article>
      ) : null}

      {!query ? (
        <article className="panel note">
          <p className="muted">{t("search.prompt")}</p>
        </article>
      ) : null}

      {query && !loading && results?.length === 0 ? (
        <article className="panel note" data-testid="search-empty">
          <p className="muted">{t("search.empty")}</p>
        </article>
      ) : null}

      {results && results.length > 0 ? (
        <div className="search-results">
          {results.map((result) =>
            result.result_type === "source" ? (
              <SourceResultCard key={result.result_id} result={result} />
            ) : (
              <WikiResultCard key={result.result_id} result={result} />
            ),
          )}
        </div>
      ) : null}
    </section>
  );
}
