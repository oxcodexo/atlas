import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";

import {
  searchSources,
  type SourceSearchResult,
} from "../api";
import { translateApiError } from "../errors";
import { formatNumber } from "../format";
import {
  COURSE_CODES,
  FORMATS,
  KINDS,
  courseDescription,
  formatLabel,
  kindLabel,
} from "../sources";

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

export function SearchPage() {
  const { t, i18n } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get("q")?.trim() ?? "";
  const course = filterValue(searchParams.get("course"), COURSE_CODES);
  const kind = filterValue(searchParams.get("kind"), KINDS);
  const format = filterValue(searchParams.get("format"), FORMATS);

  const [term, setTerm] = useState(query);
  const [results, setResults] = useState<SourceSearchResult[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setTerm(query);
  }, [query]);

  useEffect(() => {
    if (!query) {
      setResults(null);
      setError(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    searchSources({ q: query, course, kind, format })
      .then((body) => {
        if (cancelled) {
          return;
        }
        setResults(body.items);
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
          {results.map((result) => (
            <article
              className="panel search-result"
              data-testid={`search-result-${result.chunk_id}`}
              key={result.chunk_id}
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
          ))}
        </div>
      ) : null}
    </section>
  );
}
