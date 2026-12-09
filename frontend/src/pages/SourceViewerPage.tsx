import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";

import {
  archiveSource,
  getSource,
  reingestSource,
  uploadSourceVersion,
  type Source,
  type SourceBlock,
  type SourcePage,
} from "../api";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { translateApiError } from "../errors";
import { formatDate, formatNumber } from "../format";
import {
  SENSITIVITY_CLASS,
  SOURCE_STATUS_CLASS,
  blockKindLabel,
  courseDescription,
  engineLabel,
  formatLabel,
  isSourceInFlight,
  jobStatusLabel,
  kindLabel,
  sensitivityLabel,
  stageLabel,
  statusLabel,
} from "../sources";
import { usePolling } from "../usePolling";

type BoundingBox = [number, number, number, number];

function parseBoundingBox(value: string | null): BoundingBox | null {
  if (!value) {
    return null;
  }
  let numbers: unknown = null;
  try {
    numbers = JSON.parse(value);
  } catch {
    numbers = value.split(",").map((part) => Number(part.trim()));
  }
  if (
    !Array.isArray(numbers) ||
    numbers.length !== 4 ||
    !numbers.every((item) => typeof item === "number" && Number.isFinite(item))
  ) {
    return null;
  }
  const [x0, y0, x1, y1] = numbers;
  return [
    Math.min(Math.max(x0, 0), 1),
    Math.min(Math.max(y0, 0), 1),
    Math.min(Math.max(x1, 0), 1),
    Math.min(Math.max(y1, 0), 1),
  ];
}

function normalize(value: string, language: string): string {
  return value.toLocaleLowerCase(language).replace(/\s+/g, " ").trim();
}

function blockMatchingQuote(
  page: SourcePage,
  quote: string,
  language: string,
): SourceBlock | null {
  const needle = normalize(quote, language);
  if (!needle) {
    return null;
  }
  return (
    page.blocks.find(
      (block) =>
        block.bbox !== null &&
        normalize(block.text, language).includes(needle),
    ) ?? null
  );
}

export function SourceViewerPage() {
  const { t, i18n } = useTranslation();
  const { sourceId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const [source, setSource] = useState<Source | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [versionFile, setVersionFile] = useState<File | null>(null);
  const [versionError, setVersionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try {
      const body = await getSource(sourceId);
      setSource(body);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "viewer.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [sourceId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  usePolling(
    () => void load(),
    source !== null && isSourceInFlight(source.status),
  );

  const pages = source?.pages ?? [];
  const pageParam = Number(searchParams.get("page") ?? "1");
  const selectedPage =
    pages.find((page) => page.page_number === pageParam) ?? pages[0] ?? null;

  const quote = searchParams.get("quote");
  const bbox = useMemo(
    () => parseBoundingBox(searchParams.get("bbox")),
    [searchParams],
  );
  const quoteBlock = useMemo(
    () =>
      selectedPage && quote
        ? blockMatchingQuote(selectedPage, quote, i18n.language)
        : null,
    [i18n.language, quote, selectedPage],
  );
  const highlight: BoundingBox | null = bbox ?? (quoteBlock?.bbox ?? null);

  function selectPage(pageNumber: number) {
    setSearchParams({ page: String(pageNumber) });
    setCopied(false);
  }

  function selectBlock(block: SourceBlock) {
    if (block.bbox === null) {
      return;
    }
    const next = new URLSearchParams(searchParams);
    next.set("page", String(selectedPage?.page_number ?? 1));
    next.set("bbox", block.bbox.join(","));
    setSearchParams(next);
    setCopied(false);
  }

  async function handleReingest() {
    if (source === null) {
      return;
    }
    setBusy(true);
    try {
      await reingestSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.reingestFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleArchive() {
    if (
      source === null ||
      !window.confirm(t("sources.archiveConfirm", { title: source.title }))
    ) {
      return;
    }
    setBusy(true);
    try {
      await archiveSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.archiveFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleVersionUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (source === null || versionFile === null) {
      setVersionError(t("viewer.chooseFile"));
      return;
    }
    setVersionError(null);
    setBusy(true);
    try {
      const created = await uploadSourceVersion(source.id, versionFile);
      setVersionFile(null);
      const input = form.querySelector<HTMLInputElement>('input[type="file"]');
      if (input) {
        input.value = "";
      }
      window.location.assign(`/sources/${created.id}`);
    } catch (caught) {
      setVersionError(translateApiError(caught, t, "viewer.versionFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function copyCitation() {
    if (source === null || selectedPage === null) {
      return;
    }
    const params = new URLSearchParams({ page: String(selectedPage.page_number) });
    if (highlight) {
      params.set("bbox", highlight.join(","));
    }
    if (quote) {
      params.set("quote", quote);
    }
    const url = `${window.location.origin}/sources/${source.id}?${params.toString()}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  if (loading && source === null) {
    return <p className="muted">{t("viewer.loading")}</p>;
  }

  if (error && source === null) {
    return (
      <section className="page-section">
        <p className="form-error" role="alert">
          {error}
        </p>
        <Link to="/sources">{t("viewer.back")}</Link>
      </section>
    );
  }

  if (source === null) {
    return <p className="muted">{t("viewer.notFound")}</p>;
  }

  const job = source.job;
  const inFlight = isSourceInFlight(source.status);

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">
            <Link to="/sources">{t("sources.title")}</Link> /{" "}
            {courseDescription(t, source.course)}
          </p>
          <h1>{source.title}</h1>
          <p className="muted">
            {source.filename} · v
            {formatNumber(source.version, i18n.language)} ·{" "}
            {source.page_count !== null
              ? t("sources.pageCount", {
                  count: source.page_count,
                  formatted: formatNumber(source.page_count, i18n.language),
                })
              : t("viewer.pagesUnknown")}{" "}
            ·{" "}
            <span className="badge neutral" data-testid="viewer-source-kind">
              {kindLabel(t, source.kind)}
            </span>{" "}
            <span className="badge neutral" data-testid="viewer-source-format">
              {formatLabel(t, source.format)}
            </span>{" "}
            <span
              className={`badge ${SENSITIVITY_CLASS[source.sensitivity]}`}
              data-testid="viewer-source-sensitivity"
            >
              {sensitivityLabel(t, source.sensitivity)}
            </span>{" "}
            <span className={`badge ${SOURCE_STATUS_CLASS[source.status]}`}>
              {statusLabel(t, source.status)}
            </span>
          </p>
        </div>
        <div className="source-actions">
          <button
            type="button"
            className="ghost"
            onClick={() => void copyCitation()}
            disabled={!selectedPage}
          >
            {copied ? t("viewer.copied") : t("viewer.copyCitation")}
          </button>
          <button
            type="button"
            className="ghost"
            onClick={() => void handleReingest()}
            disabled={busy || inFlight}
          >
            {t("sources.reingest")}
          </button>
          {source.status !== "archived" ? (
            <button
              type="button"
              className="ghost danger"
              onClick={() => void handleArchive()}
              disabled={busy}
            >
              {t("sources.archive")}
            </button>
          ) : null}
        </div>
      </header>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {source.sensitivity !== "course" ? (
        <article
          className="panel note sensitivity-warning"
          data-testid="viewer-sensitivity-warning"
        >
          <h2>{t("sensitivity.localTitle")}</h2>
          <p className="muted">{t("sensitivity.localOnlyWarning")}</p>
        </article>
      ) : null}

      {job ? (
        <article className="panel">
          <div className="job-heading">
            <h2>{t("viewer.ingestionJob")}</h2>
            <span
              className={`badge ${
                job.status === "succeeded"
                  ? "ok"
                  : job.status === "dead" || job.status === "failed"
                    ? "down"
                    : "pending"
              }`}
            >
              {jobStatusLabel(t, job.status)} ·{" "}
              {formatNumber(job.progress, i18n.language)}%
            </span>
          </div>
          <div className="job-progress" aria-hidden="true">
            <span style={{ width: `${job.progress}%` }} />
          </div>
          <p className="muted job-caption">
            {t("viewer.attempt", {
              attempts: formatNumber(job.attempts, i18n.language),
              max: formatNumber(job.max_attempts, i18n.language),
            })}
            {job.stage ? ` · ${stageLabel(t, job.stage)}` : ""}
            {job.finished_at
              ? t("viewer.finishedAt", {
                  date: formatDate(job.finished_at, i18n.language),
                })
              : ""}
          </p>
          {job.last_error ? (
            <TechnicalDetails>{job.last_error}</TechnicalDetails>
          ) : null}
        </article>
      ) : null}

      <div className="source-viewer">
        <aside className="panel page-list" aria-label={t("viewer.pageAria")}>
          <h2>{t("viewer.pages")}</h2>
          {pages.length === 0 ? (
            <p className="muted">{t("viewer.noPagesExtracted")}</p>
          ) : null}
          <ol>
            {pages.map((page) => (
              <li key={page.id}>
                <button
                  type="button"
                  className={
                    page.page_number === selectedPage?.page_number
                      ? "page-link active"
                      : "page-link"
                  }
                  onClick={() => selectPage(page.page_number)}
                >
                  <span>
                    {t("viewer.pageButton", {
                      number: formatNumber(page.page_number, i18n.language),
                    })}
                  </span>
                  <span className="badge neutral">
                    {engineLabel(t, page.engine)}
                  </span>
                  <span
                    className={`badge ${
                      page.quality_status === "pass" ? "ok" : "down"
                    }`}
                  >
                    {page.quality_status === "pass"
                      ? t("viewer.qualityOk")
                      : t("viewer.qualityFailed")}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </aside>

        <div className="viewer-main">
          {selectedPage ? (
            <>
              <article className="panel">
                <div className="viewer-heading">
                  <h2>
                    {t("viewer.pageButton", {
                      number: formatNumber(
                        selectedPage.page_number,
                        i18n.language,
                      ),
                    })}
                  </h2>
                  <span className="muted">
                    {engineLabel(t, selectedPage.engine)} ·{" "}
                    {t("viewer.quality", {
                      percent: formatNumber(
                        Math.round(selectedPage.quality_score * 100),
                        i18n.language,
                      ),
                    })}
                    {selectedPage.language
                      ? ` · ${selectedPage.language.toUpperCase()}`
                      : ""}
                  </span>
                </div>
                <p className="muted viewer-hint">{t("viewer.reconstructedHint")}</p>
                <div
                  className="page-preview"
                  style={{
                    aspectRatio:
                      selectedPage.width && selectedPage.height
                        ? `${selectedPage.width} / ${selectedPage.height}`
                        : "1 / 1.414",
                  }}
                >
                  {selectedPage.blocks.map((block, index) =>
                    block.bbox === null ? null : (
                      <button
                        type="button"
                        key={`${block.kind}-${index}`}
                        className={`page-block ${block.kind}`}
                        style={{
                          left: `${block.bbox[0] * 100}%`,
                          top: `${block.bbox[1] * 100}%`,
                          width: `${Math.max(block.bbox[2] - block.bbox[0], 0.005) * 100}%`,
                          height: `${Math.max(block.bbox[3] - block.bbox[1], 0.005) * 100}%`,
                        }}
                        title={block.text.slice(0, 200)}
                        onClick={() => selectBlock(block)}
                      />
                    ),
                  )}
                  {highlight ? (
                    <span
                      className="bbox-highlight"
                      style={{
                        left: `${highlight[0] * 100}%`,
                        top: `${highlight[1] * 100}%`,
                        width: `${Math.max(highlight[2] - highlight[0], 0.005) * 100}%`,
                        height: `${Math.max(highlight[3] - highlight[1], 0.005) * 100}%`,
                      }}
                      data-testid="bbox-highlight"
                    />
                  ) : null}
                </div>
                {quote ? (
                  <blockquote className="quote" data-testid="source-quote">
                    {t("viewer.quoteOpen")}
                    <span data-testid="source-quote-text">{quote}</span>
                    {t("viewer.quoteClose")}
                    {quoteBlock === null && !bbox ? (
                      <span className="muted">
                        {t("viewer.quoteNotLocated")}
                      </span>
                    ) : null}
                  </blockquote>
                ) : null}
              </article>

              <article className="panel">
                <h2>{t("viewer.extractedText")}</h2>
                <pre className="extracted">
                  {selectedPage.markdown || selectedPage.text || t("viewer.emptyPage")}
                </pre>
              </article>

              <article className="panel">
                <h2>{t("viewer.blocks")}</h2>
                <ul className="block-list">
                  {selectedPage.blocks.length === 0 ? (
                    <li className="muted">{t("viewer.noBlocks")}</li>
                  ) : null}
                  {selectedPage.blocks.map((block, index) => (
                    <li key={`${block.kind}-${index}`}>
                      <button
                        type="button"
                        className="block-link"
                        onClick={() => selectBlock(block)}
                        disabled={block.bbox === null}
                      >
                        <span
                          className={`badge ${
                            block.kind === "table"
                              ? "pending"
                              : block.kind === "formula"
                                ? "neutral"
                                : "ok"
                          }`}
                        >
                          {blockKindLabel(t, block.kind)}
                        </span>
                        <span>{block.text.slice(0, 300)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </article>
            </>
          ) : (
            <article className="panel note">
              <p className="muted">
                {inFlight ? t("viewer.ingesting") : t("viewer.noPages")}
              </p>
            </article>
          )}
        </div>
      </div>

      <article className="panel">
        <h2>{t("viewer.replaceTitle")}</h2>
        <p className="muted">{t("viewer.replaceBody")}</p>
        <form
          className="version-form"
          onSubmit={(event) => void handleVersionUpload(event)}
        >
          <input
            type="file"
            accept=".pdf,.docx,.pptx,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp"
            onChange={(event) => setVersionFile(event.target.files?.[0] ?? null)}
          />
          <button
            type="submit"
            className="primary"
            disabled={busy || versionFile === null}
          >
            {t("viewer.createVersion")}
          </button>
          {versionError ? (
            <p className="form-error" role="alert">
              {versionError}
            </p>
          ) : null}
        </form>
      </article>
    </section>
  );
}
