import type { TFunction } from "i18next";
import {
  useCallback,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { RefreshCw, TriangleAlert, UploadCloud, X } from "lucide-react";

import {
  decideSourceBatchDuplicate,
  listSourceBatches,
  retrySourceBatchItem,
  uploadSourceBatch,
  type SourceBatch,
  type SourceBatchItem,
  type SourceBatchState,
  type SourceBatchStatus,
  type SourceCourse,
  type SourceKind,
  type SourceSensitivity,
} from "../api";
import { SUPPORTED_ACCEPT, detectKind, detectTitle } from "../batchImport";
import { translateApiError, translateCode } from "../errors";
import { formatNumber } from "../format";
import { hasTranslation } from "../i18n";
import { hintClass } from "../lib/styles";
import { cn } from "../lib/utils";
import {
  COURSE_CODES,
  KINDS,
  SENSITIVITIES,
  courseDescription,
  formatLabel,
  kindLabel,
  sensitivityBadgeVariant,
  sensitivityLabel,
  stageLabel,
  type SourceBadgeVariant,
} from "../sources";
import { usePolling } from "../usePolling";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { NativeSelect } from "./ui/native-select";
import { Notice } from "./ui/notice";
import { ErrorState } from "./ui/state";
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip";
import { TechnicalDetails } from "./TechnicalDetails";

interface StagedFile {
  key: string;
  file: File;
  title: string;
  kind: SourceKind;
  course: SourceCourse;
  sensitivity: SourceSensitivity;
  courseOverridden: boolean;
  sensitivityOverridden: boolean;
}

let stagedSequence = 0;

function stagedKey(file: File): string {
  stagedSequence += 1;
  return `${file.name}:${file.size}:${file.lastModified}:${stagedSequence}`;
}

function batchNeedsAttention(batch: SourceBatch): boolean {
  return !batch.completed || batch.items.some((item) => item.retryable);
}

function batchStateBadgeVariant(state: SourceBatchState): SourceBadgeVariant {
  switch (state) {
    case "ready":
      return "success";
    case "failed":
      return "destructive";
    case "queued":
    case "converting":
    case "duplicate":
      return "warning";
    case "skipped":
    case "superseded":
    case "trashed":
      return "muted";
  }
}

function batchStateLabel(t: TFunction, state: SourceBatchState): string {
  const key = `sources.batchState.${state}`;
  return hasTranslation(key) ? t(key) : state;
}

function batchStatusLabel(t: TFunction, status: SourceBatchStatus): string {
  const key = `sources.batchStatus.${status}`;
  return hasTranslation(key) ? t(key) : status;
}

const DESKTOP_STAGED_QUERY = "(min-width: 1280px)";

function subscribeDesktopStagedLayout(callback: () => void) {
  const mediaQuery = window.matchMedia(DESKTOP_STAGED_QUERY);
  mediaQuery.addEventListener("change", callback);
  return () => mediaQuery.removeEventListener("change", callback);
}

function getDesktopStagedLayoutSnapshot() {
  return window.matchMedia(DESKTOP_STAGED_QUERY).matches;
}

function getDesktopStagedLayoutServerSnapshot() {
  return true;
}

function useDesktopStagedLayout() {
  return useSyncExternalStore(
    subscribeDesktopStagedLayout,
    getDesktopStagedLayoutSnapshot,
    getDesktopStagedLayoutServerSnapshot,
  );
}

function StagedFilename({ name }: { name: string }) {
  return (
    <code
      className="block min-w-0 max-w-full flex-1 truncate rounded-md bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground"
      title={name}
    >
      {name}
    </code>
  );
}

function StagedRemoveButton({
  filename,
  index,
  onRemove,
}: {
  filename: string;
  index: number;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="size-8 shrink-0 text-destructive hover:bg-destructive/10 hover:text-destructive"
          aria-label={t("sources.batchRemoveAria", { filename })}
          data-testid={`batch-remove-${index}`}
          onClick={onRemove}
        >
          <X aria-hidden="true" />
        </Button>
      </TooltipTrigger>
      <TooltipContent side="top">{t("sources.batchRemove")}</TooltipContent>
    </Tooltip>
  );
}

function StagedTitleInput({
  row,
  index,
  onUpdate,
  id,
}: {
  row: StagedFile;
  index: number;
  onUpdate: (patch: Partial<StagedFile>) => void;
  id?: string;
}) {
  const { t } = useTranslation();
  return (
    <Input
      id={id}
      type="text"
      value={row.title}
      maxLength={300}
      aria-label={t("sources.batchRowTitleAria", {
        filename: row.file.name,
      })}
      data-testid={`batch-title-${index}`}
      className="h-8 w-full min-w-0 px-2 text-sm"
      onChange={(event) =>
        onUpdate({
          title: event.target.value,
        })
      }
    />
  );
}

function StagedKindSelect({
  row,
  index,
  onUpdate,
  id,
}: {
  row: StagedFile;
  index: number;
  onUpdate: (patch: Partial<StagedFile>) => void;
  id?: string;
}) {
  const { t } = useTranslation();
  return (
    <NativeSelect
      id={id}
      value={row.kind}
      aria-label={t("sources.batchRowKindAria", {
        filename: row.file.name,
      })}
      data-testid={`batch-kind-${index}`}
      className="h-8 w-full min-w-0 px-2 py-0 text-sm"
      onChange={(event) =>
        onUpdate({
          kind: event.target.value as SourceKind,
        })
      }
    >
      {KINDS.map((item) => (
        <option key={item} value={item}>
          {kindLabel(t, item)}
        </option>
      ))}
    </NativeSelect>
  );
}

function StagedCourseSelect({
  row,
  index,
  onUpdate,
  id,
}: {
  row: StagedFile;
  index: number;
  onUpdate: (patch: Partial<StagedFile>) => void;
  id?: string;
}) {
  const { t } = useTranslation();
  return (
    <NativeSelect
      id={id}
      value={row.course}
      aria-label={t("sources.batchRowCourseAria", {
        filename: row.file.name,
      })}
      data-testid={`batch-course-${index}`}
      className="h-8 w-full min-w-0 px-2 py-0 text-sm"
      onChange={(event) =>
        onUpdate({
          course: event.target.value as SourceCourse,
          courseOverridden: true,
        })
      }
    >
      {COURSE_CODES.map((item) => (
        <option key={item} value={item}>
          {courseDescription(t, item)}
        </option>
      ))}
    </NativeSelect>
  );
}

function StagedSensitivitySelect({
  row,
  index,
  onUpdate,
  id,
}: {
  row: StagedFile;
  index: number;
  onUpdate: (patch: Partial<StagedFile>) => void;
  id?: string;
}) {
  const { t } = useTranslation();
  return (
    <NativeSelect
      id={id}
      value={row.sensitivity}
      aria-label={t("sources.batchRowSensitivityAria", {
        filename: row.file.name,
      })}
      data-testid={`batch-sensitivity-${index}`}
      className="h-8 w-full min-w-0 px-2 py-0 text-sm"
      onChange={(event) =>
        onUpdate({
          sensitivity: event.target.value as SourceSensitivity,
          sensitivityOverridden: true,
        })
      }
    >
      {SENSITIVITIES.map((item) => (
        <option key={item} value={item}>
          {sensitivityLabel(t, item)}
        </option>
      ))}
    </NativeSelect>
  );
}

export function SourceBatchDialog({
  open,
  onOpenChange,
  onSourcesChanged,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSourcesChanged: () => void | Promise<void>;
}) {
  const { t } = useTranslation();
  const desktopStaged = useDesktopStagedLayout();
  const [batches, setBatches] = useState<SourceBatch[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [defaultCourse, setDefaultCourse] = useState<SourceCourse>("ada");
  const [defaultSensitivity, setDefaultSensitivity] =
    useState<SourceSensitivity>("course");
  const [staged, setStaged] = useState<StagedFile[]>([]);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [decidingId, setDecidingId] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);

  const loadBatches = useCallback(async () => {
    try {
      const body = await listSourceBatches();
      setBatches(body.items.filter(batchNeedsAttention));
      setLoadError(null);
    } catch (caught) {
      setLoadError(translateApiError(caught, t, "sources.batchLoadFailed"));
    }
  }, [t]);

  useEffect(() => {
    if (open) {
      void loadBatches();
    }
  }, [loadBatches, open]);

  usePolling(
    () => void loadBatches(),
    open && batches.some((batch) => !batch.completed),
  );

  function replaceBatch(updated: SourceBatch) {
    setBatches((current) =>
      current
        .map((batch) => (batch.id === updated.id ? updated : batch))
        .filter(batchNeedsAttention),
    );
  }

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      setStaged([]);
      setDragActive(false);
      setUploadError(null);
      setActionError(null);
    }
    onOpenChange(nextOpen);
  }

  function changeDefaultCourse(next: SourceCourse) {
    setDefaultCourse(next);
    setStaged((rows) =>
      rows.map((row) =>
        row.courseOverridden ? row : { ...row, course: next },
      ),
    );
  }

  function changeDefaultSensitivity(next: SourceSensitivity) {
    setDefaultSensitivity(next);
    setStaged((rows) =>
      rows.map((row) =>
        row.sensitivityOverridden
          ? row
          : { ...row, sensitivity: next },
      ),
    );
  }

  function stageFiles(files: File[]) {
    if (files.length === 0) {
      return;
    }
    setUploadError(null);
    setStaged((rows) => [
      ...rows,
      ...files.map((file) => ({
        key: stagedKey(file),
        file,
        title: detectTitle(file.name),
        kind: detectKind(file.name),
        course: defaultCourse,
        sensitivity: defaultSensitivity,
        courseOverridden: false,
        sensitivityOverridden: false,
      })),
    ]);
  }

  function handleFilesSelected(event: React.ChangeEvent<HTMLInputElement>) {
    stageFiles(Array.from(event.target.files ?? []));
    event.target.value = "";
  }

  function handleDragOver(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = "copy";
    }
    setDragActive(true);
  }

  function handleDragLeave(event: React.DragEvent<HTMLDivElement>) {
    const next = event.relatedTarget;
    if (next instanceof Node && event.currentTarget.contains(next)) {
      return;
    }
    setDragActive(false);
  }

  function handleDrop(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragActive(false);
    stageFiles(Array.from(event.dataTransfer?.files ?? []));
  }

  function updateStagedRow(key: string, patch: Partial<StagedFile>) {
    setStaged((rows) =>
      rows.map((row) => (row.key === key ? { ...row, ...patch } : row)),
    );
  }

  function removeStagedRow(key: string) {
    setStaged((rows) => rows.filter((row) => row.key !== key));
  }

  async function handleBatchImport(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (staged.length === 0) {
      setUploadError(t("sources.batchFilesRequired"));
      return;
    }
    setUploading(true);
    setUploadError(null);
    try {
      const created = await uploadSourceBatch({
        files: staged.map((row) => row.file),
        defaultCourse,
        defaultSensitivity,
        items: staged.map((row) => ({
          title: row.title.trim() || detectTitle(row.file.name),
          course: row.course,
          kind: row.kind,
          sensitivity: row.sensitivity,
        })),
      });
      setStaged([]);
      setBatches((current) =>
        batchNeedsAttention(created)
          ? [created, ...current.filter((batch) => batch.id !== created.id)]
          : current.filter((batch) => batch.id !== created.id),
      );
      await onSourcesChanged();
    } catch (caught) {
      setUploadError(
        translateApiError(caught, t, "sources.batchUploadFailed"),
      );
    } finally {
      setUploading(false);
    }
  }

  async function handleRetry(batchId: string, itemId: string) {
    setRetryingId(itemId);
    setActionError(null);
    try {
      const updated = await retrySourceBatchItem(batchId, itemId);
      replaceBatch(updated);
      await onSourcesChanged();
    } catch (caught) {
      setActionError(translateApiError(caught, t, "sources.batchRetryFailed"));
    } finally {
      setRetryingId(null);
    }
  }

  async function handleDuplicateDecision(
    batchId: string,
    itemId: string,
    decision: "skip" | "add_version",
  ) {
    setDecidingId(itemId);
    setActionError(null);
    try {
      const updated = await decideSourceBatchDuplicate(
        batchId,
        itemId,
        decision,
      );
      replaceBatch(updated);
      await onSourcesChanged();
    } catch (caught) {
      setActionError(
        translateApiError(caught, t, "sources.batchDuplicateFailed"),
      );
    } finally {
      setDecidingId(null);
    }
  }

  const sensitiveSelected =
    defaultSensitivity !== "course" ||
    staged.some((row) => row.sensitivity !== "course");

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent
        closeLabel={t("common.close")}
        data-testid="add-sources-dialog"
        className="max-h-[90vh] w-[calc(100%-2rem)] max-w-6xl grid-cols-1 overflow-y-auto p-5 max-sm:inset-0 max-sm:left-0 max-sm:top-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-screen max-sm:max-w-none max-sm:translate-x-0 max-sm:translate-y-0 max-sm:rounded-none max-sm:border-0 max-sm:p-4 sm:p-6"
      >
        <DialogHeader className="pr-8">
          <DialogTitle>{t("sources.addSources")}</DialogTitle>
          <DialogDescription>{t("sources.addSourcesLead")}</DialogDescription>
        </DialogHeader>

        <div
          className="grid min-w-0 grid-cols-1 gap-5"
          data-testid="source-batch-panel"
          onDragEnter={handleDragOver}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          <form
            className="grid min-w-0 grid-cols-1 gap-4"
            onSubmit={(event) => void handleBatchImport(event)}
          >
            <div
              data-testid="batch-dropzone"
              className={cn(
                "flex min-w-0 flex-col items-center justify-center gap-2.5 rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors",
                dragActive
                  ? "border-primary bg-accent/70"
                  : "border-border bg-muted/40 hover:border-primary/40",
              )}
            >
              <span className="grid size-10 place-items-center rounded-xl bg-card text-primary shadow-sm ring-1 ring-inset ring-primary/15">
                <UploadCloud className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 space-y-1">
                <p className="m-0 text-sm font-bold tracking-[-0.01em] text-foreground">
                  {t("sources.batchDropTitle")}
                </p>
                <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                  {t("sources.batchDropHint")}
                </p>
              </div>
              <Label htmlFor="batch-files-input" className="sr-only">
                {t("sources.batchFiles")}
              </Label>
              <Input
                id="batch-files-input"
                type="file"
                multiple
                accept={SUPPORTED_ACCEPT}
                data-testid="batch-files-input"
                onChange={handleFilesSelected}
                className="h-auto w-full min-w-0 max-w-md cursor-pointer border-border bg-card p-1.5 text-xs file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-secondary file:px-2.5 file:py-1.5 file:text-xs file:font-semibold file:text-secondary-foreground hover:file:bg-accent"
              />
            </div>

            <div className="grid min-w-0 gap-3 sm:grid-cols-2">
              <div className="grid min-w-0 gap-1.5">
                <Label
                  htmlFor="batch-default-course"
                  className="block text-xs font-semibold text-muted-foreground"
                >
                  {t("sources.batchDefaultCourse")}
                </Label>
                <NativeSelect
                  id="batch-default-course"
                  data-testid="batch-default-course"
                  className="min-w-0"
                  value={defaultCourse}
                  onChange={(event) =>
                    changeDefaultCourse(event.target.value as SourceCourse)
                  }
                >
                  {COURSE_CODES.map((item) => (
                    <option key={item} value={item}>
                      {courseDescription(t, item)}
                    </option>
                  ))}
                </NativeSelect>
              </div>
              <div className="grid min-w-0 gap-1.5">
                <Label
                  htmlFor="batch-default-sensitivity"
                  className="block text-xs font-semibold text-muted-foreground"
                >
                  {t("sources.batchDefaultSensitivity")}
                </Label>
                <NativeSelect
                  id="batch-default-sensitivity"
                  data-testid="batch-default-sensitivity"
                  className="min-w-0"
                  value={defaultSensitivity}
                  onChange={(event) =>
                    changeDefaultSensitivity(
                      event.target.value as SourceSensitivity,
                    )
                  }
                >
                  {SENSITIVITIES.map((item) => (
                    <option key={item} value={item}>
                      {sensitivityLabel(t, item)}
                    </option>
                  ))}
                </NativeSelect>
              </div>
            </div>

            {sensitiveSelected ? (
              <Notice
                variant="warning"
                role="status"
                testId="batch-sensitivity-warning"
              >
                {t("sensitivity.uploadWarning")}
              </Notice>
            ) : null}

            {staged.length > 0 ? (
              <div className="grid min-w-0 gap-2" data-testid="batch-staged">
                <div className="flex min-w-0 items-center justify-between gap-2">
                  <h3 className="m-0 text-sm font-bold tracking-[-0.01em] text-foreground">
                    {t("sources.batchStagedTitle")}
                  </h3>
                  <Badge variant="muted">{staged.length}</Badge>
                </div>
                {desktopStaged ? (
                  <div className="min-w-0 overflow-x-auto rounded-lg border border-border bg-card">
                    <table
                      className="w-full table-fixed border-collapse text-sm"
                      aria-label={t("sources.batchStagedTitle")}
                      data-testid="batch-staged-table"
                    >
                      <colgroup>
                        <col className="w-[19%]" />
                        <col />
                        <col className="w-[8.5rem]" />
                        <col className="w-[10rem]" />
                        <col className="w-[8rem]" />
                        <col className="w-11" />
                      </colgroup>
                      <thead>
                        <tr className="bg-muted/60">
                          <th
                            scope="col"
                            className="break-words px-2 py-2 text-left align-bottom text-xs font-semibold text-muted-foreground"
                          >
                            {t("sources.file")}
                          </th>
                          <th
                            scope="col"
                            className="break-words px-2 py-2 text-left align-bottom text-xs font-semibold text-muted-foreground"
                          >
                            {t("sources.titleLabel")}
                          </th>
                          <th
                            scope="col"
                            className="break-words px-2 py-2 text-left align-bottom text-xs font-semibold text-muted-foreground"
                          >
                            {t("sources.kind")}
                          </th>
                          <th
                            scope="col"
                            className="break-words px-2 py-2 text-left align-bottom text-xs font-semibold text-muted-foreground"
                          >
                            {t("sources.course")}
                          </th>
                          <th
                            scope="col"
                            className="break-words px-2 py-2 text-left align-bottom text-xs font-semibold text-muted-foreground"
                          >
                            {t("sources.sensitivity")}
                          </th>
                          <th
                            scope="col"
                            className="px-1 py-2 text-right text-xs font-semibold text-muted-foreground"
                          >
                            <span className="sr-only">
                              {t("sources.batchRemove")}
                            </span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {staged.map((row, index) => {
                          const update = (patch: Partial<StagedFile>) =>
                            updateStagedRow(row.key, patch);
                          return (
                            <tr
                              key={row.key}
                              className="border-t border-border"
                              data-testid={`batch-staged-row-${index}`}
                            >
                              <td className="min-w-0 px-2 py-1.5 align-middle">
                                <StagedFilename name={row.file.name} />
                              </td>
                              <td className="min-w-0 px-2 py-1.5 align-middle">
                                <StagedTitleInput
                                  row={row}
                                  index={index}
                                  onUpdate={update}
                                />
                              </td>
                              <td className="min-w-0 px-2 py-1.5 align-middle">
                                <StagedKindSelect
                                  row={row}
                                  index={index}
                                  onUpdate={update}
                                />
                              </td>
                              <td className="min-w-0 px-2 py-1.5 align-middle">
                                <StagedCourseSelect
                                  row={row}
                                  index={index}
                                  onUpdate={update}
                                />
                              </td>
                              <td className="min-w-0 px-2 py-1.5 align-middle">
                                <StagedSensitivitySelect
                                  row={row}
                                  index={index}
                                  onUpdate={update}
                                />
                              </td>
                              <td className="px-1 py-1.5 text-right align-middle">
                                <StagedRemoveButton
                                  filename={row.file.name}
                                  index={index}
                                  onRemove={() => removeStagedRow(row.key)}
                                />
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div
                    className="grid min-w-0 gap-2"
                    data-testid="batch-staged-cards"
                  >
                    {staged.map((row, index) => {
                      const update = (patch: Partial<StagedFile>) =>
                        updateStagedRow(row.key, patch);
                      return (
                        <div
                          key={row.key}
                          className="grid min-w-0 gap-2 rounded-lg border border-border bg-card p-3"
                          data-testid={`batch-staged-row-${index}`}
                        >
                          <div className="flex min-w-0 items-center justify-between gap-2">
                            <StagedFilename name={row.file.name} />
                            <StagedRemoveButton
                              filename={row.file.name}
                              index={index}
                              onRemove={() => removeStagedRow(row.key)}
                            />
                          </div>
                          <div className="grid min-w-0 gap-2 sm:grid-cols-2">
                            <div className="grid min-w-0 gap-1 sm:col-span-2">
                              <Label
                                htmlFor={`batch-card-title-${index}`}
                                className="text-[11px] font-semibold text-muted-foreground"
                              >
                                {t("sources.titleLabel")}
                              </Label>
                              <StagedTitleInput
                                row={row}
                                index={index}
                                onUpdate={update}
                                id={`batch-card-title-${index}`}
                              />
                            </div>
                            <div className="grid min-w-0 gap-1">
                              <Label
                                htmlFor={`batch-card-kind-${index}`}
                                className="text-[11px] font-semibold text-muted-foreground"
                              >
                                {t("sources.kind")}
                              </Label>
                              <StagedKindSelect
                                row={row}
                                index={index}
                                onUpdate={update}
                                id={`batch-card-kind-${index}`}
                              />
                            </div>
                            <div className="grid min-w-0 gap-1">
                              <Label
                                htmlFor={`batch-card-course-${index}`}
                                className="text-[11px] font-semibold text-muted-foreground"
                              >
                                {t("sources.course")}
                              </Label>
                              <StagedCourseSelect
                                row={row}
                                index={index}
                                onUpdate={update}
                                id={`batch-card-course-${index}`}
                              />
                            </div>
                            <div className="grid min-w-0 gap-1">
                              <Label
                                htmlFor={`batch-card-sensitivity-${index}`}
                                className="text-[11px] font-semibold text-muted-foreground"
                              >
                                {t("sources.sensitivity")}
                              </Label>
                              <StagedSensitivitySelect
                                row={row}
                                index={index}
                                onUpdate={update}
                                id={`batch-card-sensitivity-${index}`}
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : null}

            {uploadError ? (
              <ErrorState message={uploadError} testId="batch-upload-error" />
            ) : null}

            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="submit"
                disabled={uploading}
                data-testid="batch-import-submit"
              >
                <UploadCloud aria-hidden="true" />
                {uploading
                  ? t("sources.batchImporting")
                  : t("sources.batchImport")}
              </Button>
              <span className={hintClass}>{t("sources.supported")}</span>
            </div>
          </form>

          {loadError ? (
            <ErrorState message={loadError} testId="batch-load-error" />
          ) : null}
          {actionError ? (
            <ErrorState message={actionError} testId="batch-action-error" />
          ) : null}

          {batches.length > 0 ? (
            <div
              className="grid min-w-0 gap-3"
              data-testid="source-batches"
              role="region"
              aria-label={t("sources.batchTitle")}
            >
              {batches.map((batch) => (
                <BatchCard
                  key={batch.id}
                  batch={batch}
                  retryingId={retryingId}
                  decidingId={decidingId}
                  onRetry={(itemId) => void handleRetry(batch.id, itemId)}
                  onDuplicateDecision={(itemId, decision) =>
                    void handleDuplicateDecision(batch.id, itemId, decision)
                  }
                />
              ))}
            </div>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function BatchCard({
  batch,
  retryingId,
  decidingId,
  onRetry,
  onDuplicateDecision,
}: {
  batch: SourceBatch;
  retryingId: string | null;
  decidingId: string | null;
  onRetry: (itemId: string) => void;
  onDuplicateDecision: (
    itemId: string,
    decision: "skip" | "add_version",
  ) => void;
}) {
  const { t, i18n } = useTranslation();

  return (
    <Card className="min-w-0 p-4 sm:p-5" data-testid={`batch-${batch.id}`}>
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          <h3 className="m-0 text-sm font-bold tracking-[-0.01em] text-foreground">
            {t("sources.batchCardTitle")}
          </h3>
          <p
            className={hintClass}
            data-testid={`batch-summary-${batch.id}`}
          >
            {t("sources.batchSummary", {
              ready: formatNumber(batch.ready_count, i18n.language),
              total: formatNumber(batch.total_count, i18n.language),
              failed: formatNumber(batch.failed_count, i18n.language),
            })}
          </p>
        </div>
        <Badge
          variant={batch.completed ? "success" : "warning"}
          data-testid={`batch-status-${batch.id}`}
        >
          {batchStatusLabel(t, batch.status)}
        </Badge>
      </div>

      <div className="mt-3 grid min-w-0 gap-3">
        {batch.items.map((item) => (
          <BatchItemRow
            key={item.id}
            item={item}
            retrying={retryingId === item.id}
            deciding={decidingId === item.id}
            onRetry={() => onRetry(item.id)}
            onDuplicateDecision={(decision) =>
              onDuplicateDecision(item.id, decision)
            }
          />
        ))}
      </div>
    </Card>
  );
}

function BatchItemRow({
  item,
  retrying,
  deciding,
  onRetry,
  onDuplicateDecision,
}: {
  item: SourceBatchItem;
  retrying: boolean;
  deciding: boolean;
  onRetry: () => void;
  onDuplicateDecision: (decision: "skip" | "add_version") => void;
}) {
  const { t, i18n } = useTranslation();
  const errorText = item.error
    ? translateCode(
        item.error.code,
        item.error.details,
        item.error.message,
        t,
      )
    : null;
  const stageText = item.stage
    ? stageLabel(t, item.stage)
    : batchStateLabel(t, item.state);

  return (
    <div
      className="grid min-w-0 gap-2 border-t border-border pt-3 first:border-t-0 first:pt-0"
      data-testid={`batch-item-${item.id}`}
    >
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-1.5">
          <div className="flex min-w-0 flex-wrap items-baseline gap-2">
            <strong className="min-w-0 break-words text-sm text-foreground [overflow-wrap:anywhere]">
              {item.title}
            </strong>
            <code
              className="block min-w-0 max-w-full truncate rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground"
              title={item.filename}
            >
              {item.filename}
            </code>
          </div>
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <Badge variant="outline">{courseDescription(t, item.course)}</Badge>
            <Badge variant="outline">{kindLabel(t, item.kind)}</Badge>
            <Badge variant="outline">{formatLabel(t, item.format)}</Badge>
            <Badge
              variant={sensitivityBadgeVariant(item.sensitivity)}
              data-testid={`batch-item-sensitivity-${item.id}`}
            >
              {sensitivityLabel(t, item.sensitivity)}
            </Badge>
            <Badge
              variant={batchStateBadgeVariant(item.state)}
              data-testid={`batch-item-state-${item.id}`}
            >
              {batchStateLabel(t, item.state)}
            </Badge>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {item.source_id ? (
            <Button asChild variant="ghost" size="sm">
              <Link to={`/sources/${item.source_id}`}>
                {t("sources.open")}
              </Link>
            </Button>
          ) : null}
          {item.retryable ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={retrying}
              data-testid={`batch-item-retry-${item.id}`}
              onClick={onRetry}
            >
              <RefreshCw
                aria-hidden="true"
                className={retrying ? "motion-safe:animate-spin" : undefined}
              />
              {retrying ? t("sources.batchRetrying") : t("sources.batchRetry")}
            </Button>
          ) : null}
        </div>
      </div>

      {item.duplicate ? (
        <div
          className="grid min-w-0 gap-2 rounded-lg border border-l-4 border-warning/30 border-l-warning bg-warning-soft p-3.5 text-sm text-foreground shadow-sm"
          data-testid={`batch-item-duplicate-${item.id}`}
        >
          <div className="flex items-start gap-2.5">
            <TriangleAlert
              className="mt-0.5 size-4 shrink-0 text-warning"
              aria-hidden="true"
            />
            <p className="m-0 min-w-0 text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
              {t("sources.batchDuplicateExisting", {
                title: item.duplicate.existing_source_title ?? item.filename,
                course: item.duplicate.existing_source_course
                  ? courseDescription(t, item.duplicate.existing_source_course)
                  : "?",
                version: item.duplicate.existing_source_version ?? "?",
              })}
            </p>
          </div>
          {item.duplicate.pending ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={deciding}
                data-testid={`batch-duplicate-skip-${item.id}`}
                onClick={() => onDuplicateDecision("skip")}
              >
                {t("sources.batchDuplicateSkip")}
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={deciding}
                data-testid={`batch-duplicate-version-${item.id}`}
                onClick={() => onDuplicateDecision("add_version")}
              >
                {t("sources.batchDuplicateAddVersion")}
              </Button>
            </div>
          ) : (
            <Badge
              variant="muted"
              className="justify-self-start"
              data-testid={`batch-duplicate-decision-${item.id}`}
            >
              {item.duplicate.decision === "skip"
                ? t("sources.batchDuplicateSkipped")
                : t("sources.batchDuplicateAddedVersion")}
            </Badge>
          )}
        </div>
      ) : null}

      <div className="grid min-w-0 gap-1">
        <div
          className="h-2 w-full overflow-hidden rounded-full bg-muted"
          aria-hidden="true"
        >
          <span
            className="block h-full rounded-full bg-primary transition-[width] motion-reduce:transition-none"
            style={{
              width: `${Math.max(0, Math.min(100, item.progress))}%`,
            }}
          />
        </div>
        <span
          className="text-xs text-muted-foreground"
          data-testid={`batch-item-progress-${item.id}`}
        >
          {t("sources.batchItemProgress", {
            progress: formatNumber(item.progress, i18n.language),
            stage: stageText,
          })}
        </span>
      </div>

      {item.error && errorText ? (
        <div className="grid min-w-0 gap-1.5">
          <ErrorState
            message={errorText}
            className="break-words text-xs [overflow-wrap:anywhere]"
            testId={`batch-item-error-${item.id}`}
          />
          {item.error.code === "source.ingestion_failed" ? (
            <TechnicalDetails>{item.error.message}</TechnicalDetails>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
