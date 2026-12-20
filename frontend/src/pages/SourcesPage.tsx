import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight, Plus, RefreshCw, Search } from "lucide-react";

import {
  archiveSource,
  listSources,
  reingestSource,
  type Source,
  type SourceCourse,
} from "../api";
import { SourceBatchDialog } from "../components/SourceBatchDialog";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { NativeSelect } from "../components/ui/native-select";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { translateApiError } from "../errors";
import { formatBytes, formatNumber } from "../format";
import { cn } from "../lib/utils";
import {
  COURSE_CODES,
  FORMATS,
  KINDS,
  SENSITIVITIES,
  SOURCE_STATUSES,
  courseDescription,
  courseTitle,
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

const SOURCE_FILTER_KEYS = [
  "q",
  "tutor",
  "kind",
  "format",
  "status",
  "sensitivity",
] as const;

const COLLAPSED_TUTORS_STORAGE_KEY = "atlas-sources-collapsed-tutors";

function readCollapsedTutors(): SourceCourse[] {
  try {
    const raw = window.localStorage.getItem(COLLAPSED_TUTORS_STORAGE_KEY);
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(
      (item): item is SourceCourse =>
        typeof item === "string" &&
        (COURSE_CODES as string[]).includes(item),
    );
  } catch {
    return [];
  }
}

function readEnumFilter<T extends string>(
  value: string | null,
  options: readonly T[],
): T | "all" {
  if (value !== null && (options as readonly string[]).includes(value)) {
    return value as T;
  }
  return "all";
}

export function SourcesPage() {
  const { t, i18n } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [batchOpen, setBatchOpen] = useState(false);
  const [collapsedTutors, setCollapsedTutors] =
    useState<SourceCourse[]>(readCollapsedTutors);

  const q = searchParams.get("q") ?? "";
  const tutorFilter = readEnumFilter(
    searchParams.get("tutor"),
    COURSE_CODES,
  );
  const kindFilter = readEnumFilter(searchParams.get("kind"), KINDS);
  const formatFilter = readEnumFilter(searchParams.get("format"), FORMATS);
  const statusFilter = readEnumFilter(
    searchParams.get("status"),
    SOURCE_STATUSES,
  );
  const sensitivityFilter = readEnumFilter(
    searchParams.get("sensitivity"),
    SENSITIVITIES,
  );
  const includeArchived = statusFilter === "archived";

  const load = useCallback(async () => {
    try {
      const body = await listSources(includeArchived);
      setSources(body.items);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [includeArchived, t]);

  useEffect(() => {
    void load();
  }, [load]);

  usePolling(
    () => void load(),
    sources.some((source) => isSourceInFlight(source.status)),
  );

  function setFilter(key: (typeof SOURCE_FILTER_KEYS)[number], value: string) {
    const next = new URLSearchParams(searchParams);
    if (!value || value === "all") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  }

  function clearFilters() {
    const next = new URLSearchParams(searchParams);
    for (const key of SOURCE_FILTER_KEYS) {
      next.delete(key);
    }
    setSearchParams(next, { replace: true });
  }

  function toggleTutor(course: SourceCourse) {
    setCollapsedTutors((current) => {
      const next = current.includes(course)
        ? current.filter((item) => item !== course)
        : [...current, course];
      try {
        window.localStorage.setItem(
          COLLAPSED_TUTORS_STORAGE_KEY,
          JSON.stringify(next),
        );
      } catch {
        // Storage can be unavailable in private browsing; collapse still works.
      }
      return next;
    });
  }

  const normalizedQuery = q
    .trim()
    .toLocaleLowerCase(i18n.language);
  const visibleSources = sources.filter((source) => {
    if (normalizedQuery) {
      const title = source.title.toLocaleLowerCase(i18n.language);
      const filename = source.filename.toLocaleLowerCase(i18n.language);
      if (
        !title.includes(normalizedQuery) &&
        !filename.includes(normalizedQuery)
      ) {
        return false;
      }
    }
    if (tutorFilter !== "all" && source.course !== tutorFilter) {
      return false;
    }
    if (kindFilter !== "all" && source.kind !== kindFilter) {
      return false;
    }
    if (formatFilter !== "all" && source.format !== formatFilter) {
      return false;
    }
    if (statusFilter !== "all" && source.status !== statusFilter) {
      return false;
    }
    if (
      sensitivityFilter !== "all" &&
      source.sensitivity !== sensitivityFilter
    ) {
      return false;
    }
    return true;
  });

  const groups = COURSE_CODES.map((course) => ({
    course,
    items: visibleSources.filter((source) => source.course === course),
  })).filter(
    (group) => group.items.length > 0 || tutorFilter === group.course,
  );

  const hasActiveFilters =
    q.length > 0 ||
    tutorFilter !== "all" ||
    kindFilter !== "all" ||
    formatFilter !== "all" ||
    statusFilter !== "all" ||
    sensitivityFilter !== "all";

  async function handleReingest(source: Source) {
    setBusyId(source.id);
    try {
      await reingestSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.reingestFailed"));
    } finally {
      setBusyId(null);
    }
  }

  async function handleArchive(source: Source) {
    if (!window.confirm(t("sources.archiveConfirm", { title: source.title }))) {
      return;
    }
    setBusyId(source.id);
    try {
      await archiveSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.archiveFailed"));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section className="grid gap-5">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className="m-0 text-xs font-bold uppercase tracking-[0.18em] text-primary">
            {t("sources.eyebrow")}
          </p>
          <h1 className="m-0 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            {t("sources.title")}
          </h1>
          <p className="m-0 text-sm leading-relaxed text-muted-foreground">
            {t("sources.lead")}
          </p>
        </div>
        <Button
          type="button"
          className="shrink-0 self-start sm:self-auto"
          data-testid="add-sources-button"
          onClick={() => setBatchOpen(true)}
        >
          <Plus aria-hidden="true" />
          {t("sources.addSources")}
        </Button>
      </header>

      <SourceBatchDialog
        open={batchOpen}
        onOpenChange={setBatchOpen}
        onSourcesChanged={load}
      />

      <Card className="grid gap-4 p-4">
        <div className="relative">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={q}
            data-testid="sources-search"
            aria-label={t("sources.searchLabel")}
            placeholder={t("sources.searchPlaceholder")}
            className="pl-9"
            onChange={(event) => setFilter("q", event.target.value)}
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
            <span>{t("sources.tutorFilter")}</span>
            <NativeSelect
              data-testid="sources-tutor-filter"
              value={tutorFilter}
              onChange={(event) => setFilter("tutor", event.target.value)}
            >
              <option value="all">{t("sources.allTutors")}</option>
              {COURSE_CODES.map((course) => (
                <option key={course} value={course}>
                  {courseDescription(t, course)}
                </option>
              ))}
            </NativeSelect>
          </label>

          <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
            <span>{t("sources.kindFilter")}</span>
            <NativeSelect
              data-testid="sources-kind-filter"
              value={kindFilter}
              onChange={(event) => setFilter("kind", event.target.value)}
            >
              <option value="all">{t("sources.allKinds")}</option>
              {KINDS.map((kind) => (
                <option key={kind} value={kind}>
                  {kindLabel(t, kind)}
                </option>
              ))}
            </NativeSelect>
          </label>

          <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
            <span>{t("sources.formatFilter")}</span>
            <NativeSelect
              data-testid="sources-format-filter"
              value={formatFilter}
              onChange={(event) => setFilter("format", event.target.value)}
            >
              <option value="all">{t("sources.allFormats")}</option>
              {FORMATS.map((format) => (
                <option key={format} value={format}>
                  {formatLabel(t, format)}
                </option>
              ))}
            </NativeSelect>
          </label>

          <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
            <span>{t("sources.statusFilter")}</span>
            <NativeSelect
              data-testid="sources-status-filter"
              value={statusFilter}
              onChange={(event) => setFilter("status", event.target.value)}
            >
              <option value="all">{t("sources.allStatuses")}</option>
              {SOURCE_STATUSES.map((status) => (
                <option key={status} value={status}>
                  {statusLabel(t, status)}
                </option>
              ))}
            </NativeSelect>
          </label>

          <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
            <span>{t("sources.sensitivityFilter")}</span>
            <NativeSelect
              data-testid="sources-sensitivity-filter"
              value={sensitivityFilter}
              onChange={(event) =>
                setFilter("sensitivity", event.target.value)
              }
            >
              <option value="all">{t("sources.allSensitivities")}</option>
              {SENSITIVITIES.map((sensitivity) => (
                <option key={sensitivity} value={sensitivity}>
                  {sensitivityLabel(t, sensitivity)}
                </option>
              ))}
            </NativeSelect>
          </label>
        </div>

        {hasActiveFilters ? (
          <div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              data-testid="sources-clear-filters"
              onClick={clearFilters}
            >
              {t("sources.clearFilters")}
            </Button>
          </div>
        ) : null}
      </Card>

      {loading ? (
        <LoadingState label={t("sources.loading")} testId="sources-loading" />
      ) : null}

      {error ? <ErrorState message={error} testId="sources-error" /> : null}

      {!loading && sources.length === 0 && !error ? (
        <EmptyState
          title={t("sources.emptyTitle")}
          description={t("sources.empty")}
          testId="sources-empty"
        />
      ) : null}

      {!loading &&
      sources.length > 0 &&
      visibleSources.length === 0 ? (
        <EmptyState
          title={t("sources.emptyFilteredTitle")}
          description={t("sources.emptyFiltered")}
          testId="sources-empty-filtered"
          action={
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="sources-empty-clear"
              onClick={clearFilters}
            >
              {t("sources.clearFilters")}
            </Button>
          }
        />
      ) : null}

      {!loading && groups.length > 0 ? (
        <div className="grid gap-3">
          <h2 className="m-0 text-base font-semibold text-foreground">
            {t("sources.listTitle")}
          </h2>
          <div className="grid gap-3" data-testid="sources-groups">
            {groups.map(({ course, items }) => {
              const expanded = !collapsedTutors.includes(course);
              return (
                <Card
                  key={course}
                  className="overflow-hidden"
                  data-testid={`sources-tutor-section-${course}`}
                >
                  <h2 className="m-0">
                    <button
                      type="button"
                      className="flex w-full items-center gap-2 px-4 py-3 text-left transition-colors hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                      aria-expanded={expanded}
                      aria-controls={`sources-tutor-panel-${course}`}
                      data-testid={`sources-tutor-toggle-${course}`}
                      onClick={() => toggleTutor(course)}
                    >
                      <ChevronRight
                        className={cn(
                          "size-4 shrink-0 text-muted-foreground transition-transform",
                          expanded && "rotate-90",
                        )}
                        aria-hidden="true"
                      />
                      <span className="text-sm font-bold uppercase tracking-wide text-foreground">
                        {course.toUpperCase()}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-sm text-muted-foreground">
                        {courseTitle(t, course)}
                      </span>
                      <Badge
                        variant="muted"
                        data-testid={`sources-tutor-count-${course}`}
                      >
                        {t("sources.tutorCount", {
                          count: items.length,
                          formatted: formatNumber(
                            items.length,
                            i18n.language,
                          ),
                        })}
                      </Badge>
                    </button>
                  </h2>
                  {expanded ? (
                    <div
                      id={`sources-tutor-panel-${course}`}
                      className="grid gap-3 border-t border-border p-4"
                    >
                      {items.length > 0 ? (
                        items.map((source) => (
                          <SourceCard
                            key={source.id}
                            source={source}
                            busy={busyId === source.id}
                            onReingest={() => void handleReingest(source)}
                            onArchive={() => void handleArchive(source)}
                          />
                        ))
                      ) : (
                        <p className="m-0 text-sm text-muted-foreground">
                          {t("sources.tutorEmpty")}
                        </p>
                      )}
                    </div>
                  ) : null}
                </Card>
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}

function SourceCard({
  source,
  busy,
  onReingest,
  onArchive,
}: {
  source: Source;
  busy: boolean;
  onReingest: () => void;
  onArchive: () => void;
}) {
  const { t, i18n } = useTranslation();
  const job = source.job;
  const inFlight = isSourceInFlight(source.status);

  return (
    <Card
      className="p-4 shadow-none sm:p-5"
      data-testid={`source-${source.id}`}
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Link
              to={`/sources/${source.id}`}
              className="break-words text-base font-semibold text-foreground underline-offset-4 transition-colors hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              {source.title}
            </Link>
            <Badge
              variant="outline"
              data-testid={`source-kind-${source.id}`}
            >
              {kindLabel(t, source.kind)}
            </Badge>
            <Badge
              variant="outline"
              data-testid={`source-format-${source.id}`}
            >
              {formatLabel(t, source.format)}
            </Badge>
            <Badge
              variant={sensitivityBadgeVariant(source.sensitivity)}
              data-testid={`source-sensitivity-${source.id}`}
            >
              {sensitivityLabel(t, source.sensitivity)}
            </Badge>
            <Badge variant={sourceStatusBadgeVariant(source.status)}>
              {statusLabel(t, source.status)}
            </Badge>
            {source.version > 1 ? (
              <Badge variant="muted">
                v{formatNumber(source.version, i18n.language)}
              </Badge>
            ) : null}
          </div>
          <p className="m-0 text-xs leading-relaxed text-muted-foreground">
            {courseDescription(t, source.course)}
            {" · "}
            {formatBytes(source.size_bytes, i18n.language, t)}
            {source.page_count !== null
              ? ` · ${t("sources.pageCount", {
                  count: source.page_count,
                  formatted: formatNumber(source.page_count, i18n.language),
                })}`
              : ""}
          </p>
          <p className="m-0 text-xs text-muted-foreground">
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
              {source.filename}
            </code>{" "}
            · SHA-256{" "}
            <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
              {source.sha256.slice(0, 12)}…
            </code>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 lg:justify-end">
          <Button asChild variant="outline" size="sm">
            <Link to={`/sources/${source.id}`}>{t("sources.open")}</Link>
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            data-testid={`source-reingest-${source.id}`}
            onClick={onReingest}
            disabled={busy || inFlight}
          >
            <RefreshCw aria-hidden="true" />
            {busy ? "…" : t("sources.reingest")}
          </Button>
          {source.status !== "archived" ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-destructive hover:text-destructive"
              data-testid={`source-archive-${source.id}`}
              onClick={onArchive}
              disabled={busy}
            >
              {t("sources.archive")}
            </Button>
          ) : null}
        </div>
      </div>

      {job ? (
        <div className="mt-3 grid gap-1.5 border-t border-border pt-3">
          <div
            className="h-2 w-full overflow-hidden rounded-full bg-muted"
            aria-hidden="true"
          >
            <span
              className="block h-full rounded-full bg-primary transition-[width]"
              style={{ width: `${job.progress}%` }}
            />
          </div>
          <span className="text-xs text-muted-foreground">
            {t("sources.job", {
              status: jobStatusLabel(t, job.status),
              progress: formatNumber(job.progress, i18n.language),
            })}
            {job.stage ? ` · ${stageLabel(t, job.stage)}` : ""}
            {job.status === "queued" && job.last_error
              ? t("sources.retryScheduled")
              : ""}
          </span>
          {job.last_error ? (
            <TechnicalDetails>{job.last_error}</TechnicalDetails>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
