import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import {
  ChevronRight,
  Eye,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
} from "lucide-react";

import {
  listSources,
  reingestSource,
  restoreSource,
  trashSource,
  type Source,
  type SourceCourse,
} from "../api";
import { EditSourceMetadataDialog } from "../components/EditSourceMetadataDialog";
import { PurgeSourceDialog } from "../components/PurgeSourceDialog";
import { SourceBatchDialog } from "../components/SourceBatchDialog";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { Badge } from "../components/ui/badge";
import { Button, buttonVariants } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { NativeSelect } from "../components/ui/native-select";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "../components/ui/tooltip";
import { translateApiError } from "../errors";
import { formatBytes, formatDate, formatNumber } from "../format";
import { cn } from "../lib/utils";
import {
  COURSE_CODES,
  FORMATS,
  KINDS,
  SENSITIVITIES,
  SOURCE_FILTER_STATUSES,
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
    <label className="grid gap-1.5 text-xs font-semibold text-muted-foreground">
      <span>{label}</span>
      <NativeSelect
        data-testid={testId}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        {children}
      </NativeSelect>
    </label>
  );
}

export function SourcesPage() {
  const { t, i18n } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [batchOpen, setBatchOpen] = useState(false);
  const [metadataTarget, setMetadataTarget] = useState<Source | null>(null);
  const [purgeTarget, setPurgeTarget] = useState<Source | null>(null);
  const [collapsedTutors, setCollapsedTutors] =
    useState<SourceCourse[]>(readCollapsedTutors);
  const activeTabRef = useRef<HTMLButtonElement>(null);
  const trashTabRef = useRef<HTMLButtonElement>(null);

  const q = searchParams.get("q") ?? "";
  const tutorFilter = readEnumFilter(
    searchParams.get("tutor"),
    COURSE_CODES,
  );
  const kindFilter = readEnumFilter(searchParams.get("kind"), KINDS);
  const formatFilter = readEnumFilter(searchParams.get("format"), FORMATS);
  const statusFilter = readEnumFilter(
    searchParams.get("status"),
    SOURCE_FILTER_STATUSES,
  );
  const sensitivityFilter = readEnumFilter(
    searchParams.get("sensitivity"),
    SENSITIVITIES,
  );
  const view = searchParams.get("tab") === "trash" ? "trash" : "active";

  const load = useCallback(async () => {
    try {
      const body = await listSources(view);
      setSources(body.items);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t, view]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  usePolling(
    () =>
      void load(),
    view === "active" &&
      sources.some((source) => isSourceInFlight(source.status)),
  );

  function updateSearchParams(mutate: (params: URLSearchParams) => void) {
    // Read the live URL instead of the render-time search params: a tab or
    // filter change can arrive before the previous navigation re-renders.
    const next = new URLSearchParams(window.location.search);
    mutate(next);
    setSearchParams(next, { replace: true });
  }

  function setTab(nextView: "active" | "trash") {
    updateSearchParams((next) => {
      if (nextView === "trash") {
        next.set("tab", "trash");
      } else {
        next.delete("tab");
      }
    });
  }

  function handleTabKeyDown(
    event: ReactKeyboardEvent<HTMLButtonElement>,
    currentView: "active" | "trash",
  ) {
    let nextView: "active" | "trash" | null = null;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      nextView = currentView === "active" ? "trash" : "active";
    } else if (event.key === "Home") {
      nextView = "active";
    } else if (event.key === "End") {
      nextView = "trash";
    }
    if (!nextView) {
      return;
    }
    event.preventDefault();
    setTab(nextView);
    (nextView === "active" ? activeTabRef : trashTabRef).current?.focus();
  }

  function setFilter(key: (typeof SOURCE_FILTER_KEYS)[number], value: string) {
    updateSearchParams((next) => {
      if (!value || value === "all") {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    });
  }

  function clearFilters() {
    updateSearchParams((next) => {
      for (const key of SOURCE_FILTER_KEYS) {
        next.delete(key);
      }
    });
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

  async function handleTrash(source: Source) {
    if (!window.confirm(t("sources.trashConfirm", { title: source.title }))) {
      return;
    }
    setBusyId(source.id);
    try {
      await trashSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.trashFailed"));
    } finally {
      setBusyId(null);
    }
  }

  async function handleRestore(source: Source) {
    setBusyId(source.id);
    try {
      await restoreSource(source.id);
      await load();
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.restoreFailed"));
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

      {metadataTarget ? (
        <EditSourceMetadataDialog
          source={metadataTarget}
          open
          onOpenChange={(open) => {
            if (!open) {
              setMetadataTarget(null);
            }
          }}
          onUpdated={load}
        />
      ) : null}

      {purgeTarget ? (
        <PurgeSourceDialog
          source={purgeTarget}
          open
          onOpenChange={(open) => {
            if (!open) {
              setPurgeTarget(null);
            }
          }}
          onPurged={load}
        />
      ) : null}

      <div
        role="tablist"
        aria-label={t("sources.title")}
        className="flex gap-1 rounded-lg border border-border bg-muted/40 p-1"
      >
        <Button
          ref={activeTabRef}
          type="button"
          role="tab"
          size="sm"
          variant={view === "active" ? "secondary" : "ghost"}
          aria-selected={view === "active"}
          tabIndex={view === "active" ? 0 : -1}
          data-testid="sources-tab-active"
          onClick={() => setTab("active")}
          onKeyDown={(event) => handleTabKeyDown(event, "active")}
        >
          {t("sources.tabActive")}
        </Button>
        <Button
          ref={trashTabRef}
          type="button"
          role="tab"
          size="sm"
          variant={view === "trash" ? "secondary" : "ghost"}
          aria-selected={view === "trash"}
          tabIndex={view === "trash" ? 0 : -1}
          data-testid="sources-tab-trash"
          onClick={() => setTab("trash")}
          onKeyDown={(event) => handleTabKeyDown(event, "trash")}
        >
          <Trash2 aria-hidden="true" />
          {t("sources.tabTrash")}
        </Button>
      </div>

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
          <FilterSelect
            label={t("sources.tutorFilter")}
            testId="sources-tutor-filter"
            value={tutorFilter}
            onChange={(value) => setFilter("tutor", value)}
          >
            <option value="all">{t("sources.allTutors")}</option>
            {COURSE_CODES.map((course) => (
              <option key={course} value={course}>
                {courseDescription(t, course)}
              </option>
            ))}
          </FilterSelect>

          <FilterSelect
            label={t("sources.kindFilter")}
            testId="sources-kind-filter"
            value={kindFilter}
            onChange={(value) => setFilter("kind", value)}
          >
            <option value="all">{t("sources.allKinds")}</option>
            {KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {kindLabel(t, kind)}
              </option>
            ))}
          </FilterSelect>

          <FilterSelect
            label={t("sources.formatFilter")}
            testId="sources-format-filter"
            value={formatFilter}
            onChange={(value) => setFilter("format", value)}
          >
            <option value="all">{t("sources.allFormats")}</option>
            {FORMATS.map((format) => (
              <option key={format} value={format}>
                {formatLabel(t, format)}
              </option>
            ))}
          </FilterSelect>

          <FilterSelect
            label={t("sources.statusFilter")}
            testId="sources-status-filter"
            value={statusFilter}
            onChange={(value) => setFilter("status", value)}
          >
            <option value="all">{t("sources.allStatuses")}</option>
            {SOURCE_FILTER_STATUSES.map((status) => (
              <option key={status} value={status}>
                {statusLabel(t, status)}
              </option>
            ))}
          </FilterSelect>

          <FilterSelect
            label={t("sources.sensitivityFilter")}
            testId="sources-sensitivity-filter"
            value={sensitivityFilter}
            onChange={(value) => setFilter("sensitivity", value)}
          >
            <option value="all">{t("sources.allSensitivities")}</option>
            {SENSITIVITIES.map((sensitivity) => (
              <option key={sensitivity} value={sensitivity}>
                {sensitivityLabel(t, sensitivity)}
              </option>
            ))}
          </FilterSelect>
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
          title={
            view === "trash"
              ? t("sources.emptyTrashTitle")
              : t("sources.emptyTitle")
          }
          description={
            view === "trash" ? t("sources.emptyTrash") : t("sources.empty")
          }
          testId={view === "trash" ? "sources-trash-empty" : "sources-empty"}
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

      {!loading && view === "active" && groups.length > 0 ? (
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
                            onEdit={() => setMetadataTarget(source)}
                            onTrash={() => void handleTrash(source)}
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

      {!loading && view === "trash" && visibleSources.length > 0 ? (
        <div className="grid gap-3">
          <h2 className="m-0 text-base font-semibold text-foreground">
            {t("sources.trashListTitle")}
          </h2>
          <div className="grid gap-3" data-testid="sources-trash-list">
            {visibleSources.map((source) => (
              <TrashCard
                key={source.id}
                source={source}
                busy={busyId === source.id}
                onRestore={() => void handleRestore(source)}
                onPurge={() => setPurgeTarget(source)}
              />
            ))}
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
  onEdit,
  onTrash,
}: {
  source: Source;
  busy: boolean;
  onReingest: () => void;
  onEdit: () => void;
  onTrash: () => void;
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
          <CardActionLink
            to={`/sources/${source.id}`}
            label={t("sources.open")}
            testId={`source-open-${source.id}`}
          >
            <Eye aria-hidden="true" />
          </CardActionLink>
          <CardActionButton
            label={t("sources.editMetadata")}
            testId={`source-edit-${source.id}`}
            variant="ghost"
            onClick={onEdit}
            disabled={busy}
            busy={busy}
          >
            <Pencil aria-hidden="true" />
          </CardActionButton>
          <CardActionButton
            label={t("sources.reingest")}
            testId={`source-reingest-${source.id}`}
            variant="ghost"
            onClick={onReingest}
            disabled={busy || inFlight}
            busy={busy}
          >
            <RefreshCw
              aria-hidden="true"
              className={busy ? "motion-safe:animate-spin" : undefined}
            />
          </CardActionButton>
          <CardActionButton
            label={t("sources.moveToTrash")}
            testId={`source-trash-${source.id}`}
            variant="ghost"
            className="text-destructive hover:text-destructive"
            onClick={onTrash}
            disabled={busy}
            busy={busy}
          >
            <Trash2 aria-hidden="true" />
          </CardActionButton>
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

function TrashCard({
  source,
  busy,
  onRestore,
  onPurge,
}: {
  source: Source;
  busy: boolean;
  onRestore: () => void;
  onPurge: () => void;
}) {
  const { t, i18n } = useTranslation();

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
            <Badge variant="muted" data-testid={`source-trashed-${source.id}`}>
              {t("sources.trashBadge")}
            </Badge>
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
            <Badge variant="muted">
              v{formatNumber(source.version, i18n.language)}
            </Badge>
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
            {source.trashed_at
              ? ` · ${t("sources.trashedAt", {
                  date: formatDate(source.trashed_at, i18n.language),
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
          <CardActionLink
            to={`/sources/${source.id}`}
            label={t("sources.open")}
            testId={`source-open-${source.id}`}
          >
            <Eye aria-hidden="true" />
          </CardActionLink>
          <CardActionButton
            label={t("sources.restore")}
            testId={`source-restore-${source.id}`}
            variant="secondary"
            onClick={onRestore}
            disabled={busy}
            busy={busy}
          >
            <RotateCcw aria-hidden="true" />
          </CardActionButton>
          <CardActionButton
            label={t("sources.deletePermanently")}
            testId={`source-purge-${source.id}`}
            variant="ghost"
            className="text-destructive hover:text-destructive"
            onClick={onPurge}
            disabled={busy}
            busy={busy}
          >
            <Trash2 aria-hidden="true" />
          </CardActionButton>
        </div>
      </div>
    </Card>
  );
}

function CardActionLink({
  to,
  label,
  testId,
  children,
}: {
  to: string;
  label: string;
  testId: string;
  children: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          to={to}
          className={buttonVariants({ variant: "outline", size: "icon" })}
          aria-label={label}
          data-testid={testId}
        >
          {children}
        </Link>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function CardActionButton({
  label,
  testId,
  variant,
  className,
  onClick,
  disabled,
  busy,
  children,
}: {
  label: string;
  testId: string;
  variant: "ghost" | "secondary";
  className?: string;
  onClick: () => void;
  disabled: boolean;
  busy: boolean;
  children: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant={variant}
          size="icon"
          className={className}
          aria-label={label}
          aria-busy={busy || undefined}
          data-testid={testId}
          onClick={onClick}
          disabled={disabled}
        >
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}
