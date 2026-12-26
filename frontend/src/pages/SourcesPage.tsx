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
  X,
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
import {
  eyebrowClass,
  hintClass,
  mutedClass,
  sectionTitleClass,
} from "../lib/styles";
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

const filterLabelClass =
  "grid min-w-0 gap-1.5 text-xs font-semibold text-muted-foreground";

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
    <label className={filterLabelClass}>
      <span>{label}</span>
      <NativeSelect
        data-testid={testId}
        className="min-w-0"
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
    <section className="grid min-w-0 gap-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className={eyebrowClass}>{t("sources.eyebrow")}</p>
          <h1 className="m-0 text-3xl font-bold tracking-[-0.025em] text-foreground sm:text-4xl">
            {t("sources.title")}
          </h1>
          <p className={mutedClass}>{t("sources.lead")}</p>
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
        className="inline-flex w-fit max-w-full gap-1 rounded-lg border border-border bg-muted/60 p-1"
      >
        <Button
          id="sources-tab-active"
          ref={activeTabRef}
          type="button"
          role="tab"
          size="sm"
          variant="ghost"
          aria-selected={view === "active"}
          aria-controls="sources-panel-active"
          tabIndex={view === "active" ? 0 : -1}
          className={cn(
            "rounded-md",
            view === "active"
              ? "bg-card text-foreground shadow-sm ring-1 ring-border/80 hover:bg-card"
              : "text-muted-foreground hover:bg-accent/60 hover:text-accent-foreground",
          )}
          data-testid="sources-tab-active"
          onClick={() => setTab("active")}
          onKeyDown={(event) => handleTabKeyDown(event, "active")}
        >
          {t("sources.tabActive")}
        </Button>
        <Button
          id="sources-tab-trash"
          ref={trashTabRef}
          type="button"
          role="tab"
          size="sm"
          variant="ghost"
          aria-selected={view === "trash"}
          aria-controls="sources-panel-trash"
          tabIndex={view === "trash" ? 0 : -1}
          className={cn(
            "rounded-md",
            view === "trash"
              ? "bg-card text-foreground shadow-sm ring-1 ring-border/80 hover:bg-card"
              : "text-muted-foreground hover:bg-accent/60 hover:text-accent-foreground",
          )}
          data-testid="sources-tab-trash"
          onClick={() => setTab("trash")}
          onKeyDown={(event) => handleTabKeyDown(event, "trash")}
        >
          <Trash2 aria-hidden="true" />
          {t("sources.tabTrash")}
        </Button>
      </div>

      <Card className="grid min-w-0 gap-4 p-4 sm:p-5">
        <div className="relative min-w-0">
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

        <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-5">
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
          <div className="flex items-center border-t border-border pt-3">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-muted-foreground hover:text-foreground"
              data-testid="sources-clear-filters"
              onClick={clearFilters}
            >
              <X aria-hidden="true" />
              {t("sources.clearFilters")}
            </Button>
          </div>
        ) : null}
      </Card>

      <div
        id={`sources-panel-${view}`}
        role="tabpanel"
        aria-labelledby={
          view === "active" ? "sources-tab-active" : "sources-tab-trash"
        }
        className="grid min-w-0 gap-5"
      >
        {loading ? (
          <LoadingState
            label={t("sources.loading")}
            testId="sources-loading"
          />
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
            testId={
              view === "trash" ? "sources-trash-empty" : "sources-empty"
            }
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
          <div className="grid min-w-0 gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className={cn(sectionTitleClass, "text-lg")}>
                {t("sources.listTitle")}
              </h2>
              <Badge variant="muted">
                {formatNumber(visibleSources.length, i18n.language)}
              </Badge>
            </div>
            <div className="grid min-w-0 gap-3" data-testid="sources-groups">
              {groups.map(({ course, items }) => {
                const expanded = !collapsedTutors.includes(course);
                return (
                  <Card
                    key={course}
                    className="min-w-0 overflow-hidden"
                    data-testid={`sources-tutor-section-${course}`}
                  >
                    <h3 className="m-0">
                      <button
                        type="button"
                        className="group flex w-full items-center gap-2.5 px-4 py-3 text-left transition-colors hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                        aria-expanded={expanded}
                        aria-controls={
                          expanded
                            ? `sources-tutor-panel-${course}`
                            : undefined
                        }
                        data-testid={`sources-tutor-toggle-${course}`}
                        onClick={() => toggleTutor(course)}
                      >
                        <ChevronRight
                          className={cn(
                            "size-4 shrink-0 text-muted-foreground transition-transform duration-150 group-hover:text-foreground motion-reduce:transition-none",
                            expanded && "rotate-90",
                          )}
                          aria-hidden="true"
                        />
                        <span className={cn(eyebrowClass, "shrink-0")}>
                          {course.toUpperCase()}
                        </span>
                        <span className="min-w-0 flex-1 break-words text-sm leading-snug text-muted-foreground">
                          {courseTitle(t, course)}
                        </span>
                        <Badge
                          variant="muted"
                          className="shrink-0"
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
                    </h3>
                    {expanded ? (
                      <div
                        id={`sources-tutor-panel-${course}`}
                        className="grid min-w-0 gap-3 border-t border-border bg-muted/30 p-4"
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
                          <p className={mutedClass}>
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
          <div className="grid min-w-0 gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className={cn(sectionTitleClass, "text-lg")}>
                {t("sources.trashListTitle")}
              </h2>
              <Badge variant="muted">
                {formatNumber(visibleSources.length, i18n.language)}
              </Badge>
            </div>
            <div className="grid min-w-0 gap-3" data-testid="sources-trash-list">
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
      </div>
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
      className="min-w-0 p-4 shadow-none sm:p-5"
      data-testid={`source-${source.id}`}
    >
      <div className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <Link
              to={`/sources/${source.id}`}
              className="min-w-0 break-words text-base font-bold leading-snug tracking-[-0.015em] text-foreground underline-offset-4 transition-colors [overflow-wrap:anywhere] hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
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
          <p className={cn(hintClass, "min-w-0")}>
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
          <div className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1">
            <code
              className="inline-block min-w-0 max-w-full break-all rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground"
              title={source.filename}
            >
              {source.filename}
            </code>
            <span
              className="text-xs text-muted-foreground"
              aria-hidden="true"
            >
              ·
            </span>
            <span className="whitespace-nowrap text-xs text-muted-foreground">
              SHA-256
            </span>
            <code
              className="inline-block rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground"
              title={source.sha256}
            >
              {source.sha256.slice(0, 12)}…
            </code>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5 lg:justify-end">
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
            className="text-destructive hover:bg-destructive-soft hover:text-destructive"
            onClick={onTrash}
            disabled={busy}
            busy={busy}
          >
            <Trash2 aria-hidden="true" />
          </CardActionButton>
        </div>
      </div>

      {job ? (
        <div className="mt-3 grid min-w-0 gap-1.5 border-t border-border pt-3">
          <div
            className="h-2 w-full overflow-hidden rounded-full bg-muted"
            aria-hidden="true"
          >
            <span
              className="block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none"
              style={{ width: `${job.progress}%` }}
            />
          </div>
          <span className={hintClass}>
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
      className="min-w-0 p-4 shadow-none sm:p-5"
      data-testid={`source-${source.id}`}
    >
      <div className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <Link
              to={`/sources/${source.id}`}
              className="min-w-0 break-words text-base font-bold leading-snug tracking-[-0.015em] text-foreground underline-offset-4 transition-colors [overflow-wrap:anywhere] hover:text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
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
          <p className={cn(hintClass, "min-w-0")}>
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
          <div className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1">
            <code
              className="inline-block min-w-0 max-w-full break-all rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground"
              title={source.filename}
            >
              {source.filename}
            </code>
            <span
              className="text-xs text-muted-foreground"
              aria-hidden="true"
            >
              ·
            </span>
            <span className="whitespace-nowrap text-xs text-muted-foreground">
              SHA-256
            </span>
            <code
              className="inline-block rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground"
              title={source.sha256}
            >
              {source.sha256.slice(0, 12)}…
            </code>
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5 lg:justify-end">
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
            className="text-destructive hover:bg-destructive-soft hover:text-destructive"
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
