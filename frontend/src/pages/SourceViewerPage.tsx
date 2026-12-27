import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  Check,
  Copy,
  LoaderCircle,
  Pencil,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Trash2,
  Upload,
} from "lucide-react";

import { SUPPORTED_ACCEPT } from "../batchImport";
import {
  getSource,
  reingestSource,
  restoreSource,
  trashSource,
  uploadSourceVersion,
  type Source,
  type SourceBlock,
  type SourcePage,
} from "../api";
import { EditSourceMetadataDialog } from "../components/EditSourceMetadataDialog";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Notice } from "../components/ui/notice";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "../components/ui/state";
import { translateApiError } from "../errors";
import { formatDate, formatNumber } from "../format";
import { eyebrowClass, panelTitleClass } from "../lib/styles";
import { cn } from "../lib/utils";
import {
  blockKindLabel,
  courseDescription,
  engineLabel,
  formatLabel,
  isSourceInFlight,
  jobStatusLabel,
  kindLabel,
  sensitivityBadgeVariant,
  sensitivityLabel,
  sourceStatusBadgeVariant,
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

function boundingBoxesMatch(
  first: BoundingBox | null,
  second: BoundingBox | null,
): boolean {
  return (
    first !== null &&
    second !== null &&
    first.every((value, index) => Math.abs(value - second[index]) < 1e-6)
  );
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

function jobBadgeVariant(status: string) {
  if (status === "succeeded") {
    return "success" as const;
  }
  if (status === "dead" || status === "failed" || status === "cancelled") {
    return "destructive" as const;
  }
  return "warning" as const;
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
  const [metadataOpen, setMetadataOpen] = useState(false);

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
    source !== null &&
      source.trashed_at === null &&
      isSourceInFlight(source.status),
  );

  const pages = useMemo(() => source?.pages ?? [], [source]);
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

  async function handleTrash() {
    if (
      source === null ||
      !window.confirm(t("sources.trashConfirm", { title: source.title }))
    ) {
      return;
    }
    setBusy(true);
    try {
      await trashSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.trashFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleRestore() {
    if (source === null) {
      return;
    }
    setBusy(true);
    try {
      await restoreSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.restoreFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleVersionUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (source === null || versionFile === null) {
      setVersionError(t("viewer.chooseFile"));
      return;
    }
    setVersionError(null);
    setBusy(true);
    try {
      const created = await uploadSourceVersion(source.id, versionFile);
      setVersionFile(null);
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
    return <LoadingState label={t("viewer.loading")} testId="viewer-loading" />;
  }

  if (error && source === null) {
    return (
      <section className="grid min-w-0 gap-4">
        <ErrorState message={error} testId="viewer-error" />
        <div>
          <Button asChild variant="outline" size="sm">
            <Link to="/sources">
              <ArrowLeft aria-hidden="true" />
              {t("sources.title")}
            </Link>
          </Button>
        </div>
      </section>
    );
  }

  if (source === null) {
    return (
      <EmptyState
        title={t("viewer.notFound")}
        testId="viewer-not-found"
        action={
          <Button asChild variant="outline" size="sm">
            <Link to="/sources">
              <ArrowLeft aria-hidden="true" />
              {t("sources.title")}
            </Link>
          </Button>
        }
      />
    );
  }

  const job = source.job;
  const trashed = source.trashed_at !== null;
  const inFlight = !trashed && isSourceInFlight(source.status);

  return (
    <section className="grid min-w-0 grid-cols-1 gap-5 [&>*]:min-w-0 [overflow-wrap:anywhere]">
      <header className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2">
          <p className={cn(eyebrowClass, "flex flex-wrap items-center gap-2")}>
            <Link
              to="/sources"
              className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              <ArrowLeft className="size-3.5 shrink-0" aria-hidden="true" />
              {t("sources.title")}
            </Link>
            <span className="text-muted-foreground" aria-hidden="true">
              /
            </span>
            <span className="min-w-0 break-words text-muted-foreground">
              {courseDescription(t, source.course)}
            </span>
          </p>
          <h1 className="m-0 break-words text-3xl font-bold tracking-[-0.025em] text-foreground sm:text-4xl">
            {source.title}
          </h1>
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1.5 text-sm text-muted-foreground">
            <code
              className="inline-block min-w-0 max-w-full break-all rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground"
              title={source.filename}
            >
              {source.filename}
            </code>
            <span aria-hidden="true">·</span>
            <span className="whitespace-nowrap tabular-nums">
              v{formatNumber(source.version, i18n.language)}
            </span>
            <span aria-hidden="true">·</span>
            <span>
              {source.page_count !== null
                ? t("sources.pageCount", {
                    count: source.page_count,
                    formatted: formatNumber(source.page_count, i18n.language),
                  })
                : t("viewer.pagesUnknown")}
            </span>
            <Badge variant="outline" data-testid="viewer-source-kind">
              {kindLabel(t, source.kind)}
            </Badge>
            <Badge variant="outline" data-testid="viewer-source-format">
              {formatLabel(t, source.format)}
            </Badge>
            <Badge
              variant={sensitivityBadgeVariant(source.sensitivity)}
              data-testid="viewer-source-sensitivity"
            >
              {sensitivityLabel(t, source.sensitivity)}
            </Badge>
            <Badge variant={sourceStatusBadgeVariant(source.status)}>
              {statusLabel(t, source.status)}
            </Badge>
            {trashed ? (
              <Badge variant="muted" data-testid="viewer-trashed-badge">
                {t("sources.trashBadge")}
              </Badge>
            ) : null}
          </div>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-2 lg:justify-end">
          <span
            role="status"
            aria-live="polite"
            data-testid="viewer-copy-status"
            className="sr-only"
          >
            {copied ? t("viewer.copied") : ""}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="viewer-copy-citation"
            onClick={() => void copyCitation()}
            disabled={!selectedPage}
          >
            {copied ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied ? t("viewer.copied") : t("viewer.copyCitation")}
          </Button>
          {trashed ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="viewer-restore"
              onClick={() => void handleRestore()}
              disabled={busy}
              aria-busy={busy || undefined}
            >
              <RotateCcw aria-hidden="true" />
              {t("sources.restore")}
            </Button>
          ) : (
            <>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                data-testid="viewer-edit-metadata"
                onClick={() => setMetadataOpen(true)}
                disabled={busy}
                aria-busy={busy || undefined}
              >
                <Pencil aria-hidden="true" />
                {t("sources.editMetadata")}
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                data-testid="viewer-reingest"
                onClick={() => void handleReingest()}
                disabled={busy || inFlight}
                aria-busy={busy || undefined}
              >
                <RefreshCw
                  aria-hidden="true"
                  className={busy ? "motion-safe:animate-spin" : undefined}
                />
                {t("sources.reingest")}
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="text-destructive hover:bg-destructive-soft hover:text-destructive"
                data-testid="viewer-trash"
                onClick={() => void handleTrash()}
                disabled={busy}
                aria-busy={busy || undefined}
              >
                <Trash2 aria-hidden="true" />
                {t("sources.moveToTrash")}
              </Button>
            </>
          )}
        </div>
      </header>

      {metadataOpen ? (
        <EditSourceMetadataDialog
          source={source}
          open
          onOpenChange={setMetadataOpen}
          onUpdated={load}
        />
      ) : null}

      {error ? <ErrorState message={error} testId="viewer-action-error" /> : null}

      {trashed ? (
        <Notice
          variant="warning"
          icon={Trash2}
          testId="viewer-trash-state"
          className="shadow-[var(--shadow-card)]"
        >
          <div className="space-y-1">
            <h2 className="m-0 text-sm font-bold tracking-[-0.01em] text-warning">
              {t("viewer.inTrashTitle")}
            </h2>
            <p className="m-0 text-sm font-normal leading-relaxed text-warning">
              {t("viewer.inTrashBody")}
            </p>
          </div>
        </Notice>
      ) : null}

      {source.sensitivity !== "course" ? (
        <Notice
          variant="warning"
          icon={ShieldAlert}
          testId="viewer-sensitivity-warning"
          className="shadow-[var(--shadow-card)]"
        >
          <div className="space-y-1">
            <h2 className="m-0 text-sm font-bold tracking-[-0.01em] text-warning">
              {t("sensitivity.localTitle")}
            </h2>
            <p className="m-0 text-sm font-normal leading-relaxed text-warning">
              {t("sensitivity.localOnlyWarning")}
            </p>
          </div>
        </Notice>
      ) : null}

      {job && !trashed ? (
        <Card
          className="grid min-w-0 gap-3 p-4 sm:p-5"
          data-testid="viewer-ingestion-job"
        >
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <h2 className={panelTitleClass}>{t("viewer.ingestionJob")}</h2>
            <Badge variant={jobBadgeVariant(job.status)}>
              {jobStatusLabel(t, job.status)} ·{" "}
              {formatNumber(job.progress, i18n.language)}%
            </Badge>
          </div>
          <div
            role="progressbar"
            aria-label={t("viewer.ingestionJob")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={job.progress}
            className="h-2 w-full overflow-hidden rounded-full bg-muted"
          >
            <span
              className="block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none"
              style={{ width: `${job.progress}%` }}
            />
          </div>
          <p className="m-0 text-xs leading-relaxed text-muted-foreground tabular-nums">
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
        </Card>
      ) : null}

      <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(11rem,15rem)_minmax(0,1fr)] lg:items-start">
        <aside aria-label={t("viewer.pageAria")} className="min-w-0">
          <Card className="grid min-w-0 gap-3 p-4 sm:p-5">
            <h2 className={panelTitleClass}>{t("viewer.pages")}</h2>
            {pages.length === 0 ? (
              <p className="m-0 text-sm leading-relaxed text-muted-foreground">
                {t("viewer.noPagesExtracted")}
              </p>
            ) : null}
            <ol className="m-0 grid max-h-[70vh] list-none gap-1.5 overflow-auto overscroll-contain p-0">
              {pages.map((page) => {
                const active = page.page_number === selectedPage?.page_number;
                return (
                  <li key={page.id}>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className={cn(
                        "h-auto w-full min-w-0 flex-wrap justify-between gap-x-2 gap-y-1 whitespace-normal border px-3 py-2 text-left",
                        active
                          ? "border-primary/50 bg-accent text-accent-foreground shadow-sm hover:bg-accent"
                          : "border-transparent hover:border-border hover:bg-accent/60",
                      )}
                      data-testid={`viewer-page-${page.page_number}`}
                      aria-current={active ? "page" : undefined}
                      onClick={() => selectPage(page.page_number)}
                    >
                      <span className="min-w-0 break-words font-semibold">
                        {t("viewer.pageButton", {
                          number: formatNumber(
                            page.page_number,
                            i18n.language,
                          ),
                        })}
                      </span>
                      <span className="flex min-w-0 flex-wrap items-center justify-end gap-1">
                        <Badge variant="muted">
                          {engineLabel(t, page.engine)}
                        </Badge>
                        <Badge
                          variant={
                            page.quality_status === "pass"
                              ? "success"
                              : "destructive"
                          }
                        >
                          {page.quality_status === "pass"
                            ? t("viewer.qualityOk")
                            : t("viewer.qualityFailed")}
                        </Badge>
                      </span>
                    </Button>
                  </li>
                );
              })}
            </ol>
          </Card>
        </aside>

        <div className="grid min-w-0 gap-4">
          {selectedPage ? (
            <>
              <Card className="grid min-w-0 gap-3 p-4 sm:p-5">
                <div className="flex min-w-0 flex-wrap items-baseline justify-between gap-2">
                  <h2 className="m-0 text-lg font-bold tracking-[-0.015em] text-foreground">
                    {t("viewer.pageButton", {
                      number: formatNumber(
                        selectedPage.page_number,
                        i18n.language,
                      ),
                    })}
                  </h2>
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge variant="muted">
                      {engineLabel(t, selectedPage.engine)}
                    </Badge>
                    <Badge
                      variant={
                        selectedPage.quality_status === "pass"
                          ? "success"
                          : "destructive"
                      }
                    >
                      {selectedPage.quality_status === "pass"
                        ? t("viewer.qualityOk")
                        : t("viewer.qualityFailed")}
                    </Badge>
                    <span className="tabular-nums">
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
                </div>
                <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                  {t("viewer.reconstructedHint")}
                </p>
                <div
                  data-testid="viewer-page-preview"
                  className="relative isolate w-full overflow-hidden rounded-lg border border-border bg-card"
                  style={{
                    aspectRatio:
                      selectedPage.width && selectedPage.height
                        ? `${selectedPage.width} / ${selectedPage.height}`
                        : "1 / 1.414",
                    backgroundImage:
                      "linear-gradient(color-mix(in srgb, var(--foreground) 4%, transparent) 1px, transparent 1px), linear-gradient(90deg, color-mix(in srgb, var(--foreground) 4%, transparent) 1px, transparent 1px)",
                    backgroundSize: "2rem 2rem",
                  }}
                >
                  {selectedPage.blocks.map((block, index) => {
                    if (block.bbox === null) {
                      return null;
                    }
                    const active = boundingBoxesMatch(block.bbox, highlight);
                    return (
                      <button
                        type="button"
                        key={`${block.kind}-${index}`}
                        aria-label={`${blockKindLabel(t, block.kind)}: ${block.text.slice(0, 200)}`}
                        aria-pressed={active}
                        className={cn(
                          "absolute cursor-pointer border border-dashed p-0 transition-colors focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring",
                          active
                            ? "border-warning bg-highlight/50 hover:bg-highlight/60"
                            : block.kind === "table"
                              ? "border-warning/70 bg-warning-soft/70 hover:bg-warning-soft"
                              : block.kind === "formula"
                                ? "border-primary/70 bg-accent/70 hover:bg-accent"
                                : "border-primary/60 bg-primary/10 hover:bg-primary/20",
                        )}
                        style={{
                          left: `${block.bbox[0] * 100}%`,
                          top: `${block.bbox[1] * 100}%`,
                          width: `${Math.max(block.bbox[2] - block.bbox[0], 0.005) * 100}%`,
                          height: `${Math.max(block.bbox[3] - block.bbox[1], 0.005) * 100}%`,
                        }}
                        title={block.text ? block.text.slice(0, 200) : undefined}
                        onClick={() => selectBlock(block)}
                      />
                    );
                  })}
                  {highlight ? (
                    <span
                      className="pointer-events-none absolute border-2 border-warning bg-highlight/60 shadow-[0_0_0_2px_color-mix(in_srgb,var(--highlight)_45%,transparent)]"
                      style={{
                        left: `${highlight[0] * 100}%`,
                        top: `${highlight[1] * 100}%`,
                        width: `${Math.max(highlight[2] - highlight[0], 0.005) * 100}%`,
                        height: `${Math.max(highlight[3] - highlight[1], 0.005) * 100}%`,
                      }}
                      data-testid="bbox-highlight"
                      aria-hidden="true"
                    />
                  ) : null}
                </div>
                {quote ? (
                  <blockquote
                    className="m-0 rounded-r-lg border-l-4 border-warning bg-warning-soft px-4 py-3 text-sm leading-relaxed text-foreground"
                    data-testid="source-quote"
                  >
                    {t("viewer.quoteOpen")}
                    <span data-testid="source-quote-text">{quote}</span>
                    {t("viewer.quoteClose")}
                    {quoteBlock === null && !bbox ? (
                      <span className="text-muted-foreground">
                        {t("viewer.quoteNotLocated")}
                      </span>
                    ) : null}
                  </blockquote>
                ) : null}
              </Card>

              <Card className="grid min-w-0 gap-3 p-4 sm:p-5">
                <h2
                  id="viewer-extracted-text-heading"
                  className={panelTitleClass}
                >
                  {t("viewer.extractedText")}
                </h2>
                <pre
                  aria-labelledby="viewer-extracted-text-heading"
                  tabIndex={0}
                  className="m-0 max-h-[36rem] w-full max-w-full overflow-auto overscroll-contain whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-4 font-mono text-xs leading-relaxed text-foreground [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                  data-testid="viewer-extracted-text"
                >
                  {selectedPage.markdown ||
                    selectedPage.text ||
                    t("viewer.emptyPage")}
                </pre>
              </Card>

              <Card className="grid min-w-0 gap-3 p-4 sm:p-5">
                <h2 id="viewer-blocks-heading" className={panelTitleClass}>
                  {t("viewer.blocks")}
                </h2>
                <ul
                  className="m-0 grid min-w-0 list-none gap-1.5 p-0"
                  data-testid="viewer-block-list"
                  aria-labelledby="viewer-blocks-heading"
                >
                  {selectedPage.blocks.length === 0 ? (
                    <li className="text-sm text-muted-foreground">
                      {t("viewer.noBlocks")}
                    </li>
                  ) : null}
                  {selectedPage.blocks.map((block, index) => {
                    const active = boundingBoxesMatch(block.bbox, highlight);
                    return (
                      <li key={`${block.kind}-${index}`} className="min-w-0">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          aria-pressed={active}
                          className={cn(
                            "h-auto w-full min-w-0 items-start justify-start gap-2 whitespace-normal border-border bg-card p-2.5 text-left text-xs font-normal text-foreground hover:border-primary/45 hover:bg-accent/60",
                            active &&
                              "border-warning/70 bg-warning-soft/60 hover:border-warning/70 hover:bg-warning-soft/70",
                          )}
                          onClick={() => selectBlock(block)}
                          disabled={block.bbox === null}
                        >
                          <Badge
                            variant={
                              block.kind === "table"
                                ? "warning"
                                : block.kind === "formula"
                                  ? "secondary"
                                  : "outline"
                            }
                            className="shrink-0"
                          >
                            {blockKindLabel(t, block.kind)}
                          </Badge>
                          <span className="min-w-0 break-words">
                            {block.text.slice(0, 300)}
                          </span>
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              </Card>
            </>
          ) : (
            <Card className="min-w-0 p-6">
              <p
                className="m-0 flex items-start gap-2.5 text-sm leading-relaxed text-muted-foreground"
                data-testid="viewer-no-pages"
                role={inFlight ? "status" : undefined}
              >
                {inFlight ? (
                  <LoaderCircle
                    className="mt-0.5 size-4 shrink-0 animate-spin text-primary motion-reduce:animate-none"
                    aria-hidden="true"
                  />
                ) : null}
                <span>
                  {inFlight ? t("viewer.ingesting") : t("viewer.noPages")}
                </span>
              </p>
            </Card>
          )}
        </div>
      </div>

      {!trashed ? (
        <Card className="grid min-w-0 gap-3 p-4 sm:p-5">
          <div className="space-y-1">
            <h2 className={panelTitleClass}>{t("viewer.replaceTitle")}</h2>
            <p className="m-0 text-sm leading-relaxed text-muted-foreground">
              {t("viewer.replaceBody")}
            </p>
          </div>
          <form
            className="flex min-w-0 flex-wrap items-center gap-3"
            onSubmit={(event) => void handleVersionUpload(event)}
          >
            <Label htmlFor="viewer-version-file" className="sr-only">
              {t("sources.file")}
            </Label>
            <Input
              id="viewer-version-file"
              type="file"
              data-testid="viewer-version-file"
              accept={SUPPORTED_ACCEPT}
              aria-invalid={versionError ? true : undefined}
              aria-describedby={
                versionError ? "viewer-version-error" : undefined
              }
              className="h-auto w-full min-w-0 max-w-md cursor-pointer border-border bg-card p-1.5 text-xs file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-secondary file:px-2.5 file:py-1.5 file:text-xs file:font-semibold file:text-secondary-foreground hover:file:bg-accent sm:w-auto"
              onChange={(event) =>
                setVersionFile(event.target.files?.[0] ?? null)
              }
            />
            <Button
              type="submit"
              size="sm"
              className="shrink-0"
              data-testid="viewer-create-version"
              disabled={busy || versionFile === null}
            >
              <Upload aria-hidden="true" />
              {t("viewer.createVersion")}
            </Button>
            {versionError ? (
              <ErrorState
                id="viewer-version-error"
                message={versionError}
                testId="viewer-version-error"
                className="w-full min-w-0 basis-full"
              />
            ) : null}
          </form>
        </Card>
      ) : null}
    </section>
  );
}
