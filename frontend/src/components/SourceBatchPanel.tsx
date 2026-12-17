import type { TFunction } from "i18next";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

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
import { studySessionUrl } from "../controlUi";
import { translateApiError, translateCode } from "../errors";
import { formatNumber } from "../format";
import { hasTranslation } from "../i18n";
import {
  COURSE_CODES,
  KINDS,
  SENSITIVITIES,
  SENSITIVITY_CLASS,
  courseDescription,
  formatLabel,
  kindLabel,
  sensitivityLabel,
  stageLabel,
} from "../sources";
import { usePolling } from "../usePolling";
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

function itemStateClass(state: SourceBatchState): string {
  if (state === "ready") {
    return "ok";
  }
  if (state === "failed") {
    return "down";
  }
  if (state === "queued" || state === "converting" || state === "duplicate") {
    return "pending";
  }
  return "neutral";
}

function batchStateLabel(t: TFunction, state: SourceBatchState): string {
  const key = `sources.batchState.${state}`;
  return hasTranslation(key) ? t(key) : state;
}

function batchStatusLabel(t: TFunction, status: SourceBatchStatus): string {
  const key = `sources.batchStatus.${status}`;
  return hasTranslation(key) ? t(key) : status;
}

export function SourceBatchPanel({
  onSourcesChanged,
}: {
  onSourcesChanged: () => void | Promise<void>;
}) {
  const { t } = useTranslation();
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

  const loadBatches = useCallback(async () => {
    try {
      const body = await listSourceBatches();
      setBatches(body.items);
      setLoadError(null);
    } catch (caught) {
      setLoadError(translateApiError(caught, t, "sources.batchLoadFailed"));
    }
  }, [t]);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  usePolling(
    () => void loadBatches(),
    batches.some((batch) => !batch.completed),
  );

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

  function handleFilesSelected(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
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
    event.target.value = "";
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
      setBatches((current) => [
        created,
        ...current.filter((batch) => batch.id !== created.id),
      ]);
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
      setBatches((current) =>
        current.map((batch) => (batch.id === batchId ? updated : batch)),
      );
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
      setBatches((current) =>
        current.map((batch) => (batch.id === batchId ? updated : batch)),
      );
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
    <section className="batch-import" data-testid="source-batch-panel">
      <article className="panel">
        <h2>{t("sources.batchTitle")}</h2>
        <p className="muted">{t("sources.batchLead")}</p>
        <form
          className="source-form"
          onSubmit={(event) => void handleBatchImport(event)}
        >
          <label className="form-span">
            {t("sources.batchFiles")}
            <input
              type="file"
              multiple
              accept={SUPPORTED_ACCEPT}
              data-testid="batch-files-input"
              onChange={handleFilesSelected}
            />
          </label>
          <label>
            {t("sources.batchDefaultCourse")}
            <select
              data-testid="batch-default-course"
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
            </select>
          </label>
          <label>
            {t("sources.batchDefaultSensitivity")}
            <select
              data-testid="batch-default-sensitivity"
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
            </select>
          </label>
          {sensitiveSelected ? (
            <p
              className="form-span sensitivity-note"
              data-testid="batch-sensitivity-warning"
            >
              {t("sensitivity.uploadWarning")}
            </p>
          ) : null}
          {staged.length > 0 ? (
            <div className="form-span batch-staged" data-testid="batch-staged">
              <h3>{t("sources.batchStagedTitle")}</h3>
              <div className="batch-table-wrap">
                <table className="batch-table" data-testid="batch-staged-table">
                  <thead>
                    <tr>
                      <th>{t("sources.file")}</th>
                      <th>{t("sources.titleLabel")}</th>
                      <th>{t("sources.kind")}</th>
                      <th>{t("sources.course")}</th>
                      <th>{t("sources.sensitivity")}</th>
                      <th>
                        <span className="sr-only">
                          {t("sources.batchRemove")}
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {staged.map((row, index) => (
                      <tr
                        key={row.key}
                        data-testid={`batch-staged-row-${index}`}
                      >
                        <td>
                          <code>{row.file.name}</code>
                        </td>
                        <td>
                          <input
                            type="text"
                            value={row.title}
                            maxLength={300}
                            aria-label={t("sources.batchRowTitleAria", {
                              filename: row.file.name,
                            })}
                            data-testid={`batch-title-${index}`}
                            onChange={(event) =>
                              updateStagedRow(row.key, {
                                title: event.target.value,
                              })
                            }
                          />
                        </td>
                        <td>
                          <select
                            value={row.kind}
                            aria-label={t("sources.batchRowKindAria", {
                              filename: row.file.name,
                            })}
                            data-testid={`batch-kind-${index}`}
                            onChange={(event) =>
                              updateStagedRow(row.key, {
                                kind: event.target.value as SourceKind,
                              })
                            }
                          >
                            {KINDS.map((item) => (
                              <option key={item} value={item}>
                                {kindLabel(t, item)}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <select
                            value={row.course}
                            aria-label={t("sources.batchRowCourseAria", {
                              filename: row.file.name,
                            })}
                            data-testid={`batch-course-${index}`}
                            onChange={(event) =>
                              updateStagedRow(row.key, {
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
                          </select>
                        </td>
                        <td>
                          <select
                            value={row.sensitivity}
                            aria-label={t("sources.batchRowSensitivityAria", {
                              filename: row.file.name,
                            })}
                            data-testid={`batch-sensitivity-${index}`}
                            onChange={(event) =>
                              updateStagedRow(row.key, {
                                sensitivity: event.target
                                  .value as SourceSensitivity,
                                sensitivityOverridden: true,
                              })
                            }
                          >
                            {SENSITIVITIES.map((item) => (
                              <option key={item} value={item}>
                                {sensitivityLabel(t, item)}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="ghost"
                            aria-label={t("sources.batchRemoveAria", {
                              filename: row.file.name,
                            })}
                            data-testid={`batch-remove-${index}`}
                            onClick={() => removeStagedRow(row.key)}
                          >
                            {t("sources.batchRemove")}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
          {uploadError ? (
            <p
              className="form-error form-span"
              role="alert"
              data-testid="batch-upload-error"
            >
              {uploadError}
            </p>
          ) : null}
          <div className="form-span form-actions">
            <button
              type="submit"
              className="primary"
              disabled={uploading}
              data-testid="batch-import-submit"
            >
              {uploading
                ? t("sources.batchImporting")
                : t("sources.batchImport")}
            </button>
            <span className="muted">{t("sources.supported")}</span>
          </div>
        </form>
      </article>

      {loadError ? (
        <p className="form-error" role="alert">
          {loadError}
        </p>
      ) : null}
      {actionError ? (
        <p className="form-error" role="alert">
          {actionError}
        </p>
      ) : null}

      {batches.length > 0 ? (
        <div className="batch-list" data-testid="source-batches">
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
    </section>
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
  const draftUrl = batch.draft_prompt
    ? studySessionUrl(window.location, batch.draft_prompt)
    : null;

  return (
    <article className="panel batch-card" data-testid={`batch-${batch.id}`}>
      <div className="batch-heading">
        <div>
          <h3>{t("sources.batchCardTitle")}</h3>
          <p className="muted" data-testid={`batch-summary-${batch.id}`}>
            {t("sources.batchSummary", {
              ready: formatNumber(batch.ready_count, i18n.language),
              total: formatNumber(batch.total_count, i18n.language),
              failed: formatNumber(batch.failed_count, i18n.language),
            })}
          </p>
        </div>
        <span
          className={`badge ${batch.completed ? "ok" : "pending"}`}
          data-testid={`batch-status-${batch.id}`}
        >
          {batchStatusLabel(t, batch.status)}
        </span>
      </div>

      <div className="batch-items">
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

      {batch.completed && draftUrl ? (
        <p className="batch-actions">
          <a
            className="primary button-link"
            href={draftUrl}
            target="_blank"
            rel="noreferrer"
            data-testid={`batch-ask-atlas-${batch.id}`}
          >
            {t("sources.batchAskAtlas")}
          </a>
        </p>
      ) : null}
    </article>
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
    <div className="batch-item" data-testid={`batch-item-${item.id}`}>
      <div className="batch-item-main">
        <div>
          <div className="batch-item-heading">
            <strong>{item.title}</strong>
            <code className="batch-item-file">{item.filename}</code>
          </div>
          <div className="batch-item-meta">
            <span className="badge neutral">
              {courseDescription(t, item.course)}
            </span>
            <span className="badge neutral">{kindLabel(t, item.kind)}</span>
            <span className="badge neutral">{formatLabel(t, item.format)}</span>
            <span
              className={`badge ${SENSITIVITY_CLASS[item.sensitivity]}`}
              data-testid={`batch-item-sensitivity-${item.id}`}
            >
              {sensitivityLabel(t, item.sensitivity)}
            </span>
            <span
              className={`badge ${itemStateClass(item.state)}`}
              data-testid={`batch-item-state-${item.id}`}
            >
              {batchStateLabel(t, item.state)}
            </span>
          </div>
        </div>
        <div className="source-actions">
          {item.source_id ? (
            <Link className="ghost" to={`/sources/${item.source_id}`}>
              {t("sources.open")}
            </Link>
          ) : null}
          {item.retryable ? (
            <button
              type="button"
              className="ghost"
              disabled={retrying}
              data-testid={`batch-item-retry-${item.id}`}
              onClick={onRetry}
            >
              {retrying ? t("sources.batchRetrying") : t("sources.batchRetry")}
            </button>
          ) : null}
        </div>
      </div>

      {item.duplicate ? (
        <div
          className="batch-item-duplicate"
          data-testid={`batch-item-duplicate-${item.id}`}
        >
          <p className="muted">
            {t("sources.batchDuplicateExisting", {
              title: item.duplicate.existing_source_title ?? item.filename,
              course: item.duplicate.existing_source_course
                ? courseDescription(t, item.duplicate.existing_source_course)
                : "?",
              version: item.duplicate.existing_source_version ?? "?",
            })}
          </p>
          {item.duplicate.pending ? (
            <div className="source-actions">
              <button
                type="button"
                className="ghost"
                disabled={deciding}
                data-testid={`batch-duplicate-skip-${item.id}`}
                onClick={() => onDuplicateDecision("skip")}
              >
                {t("sources.batchDuplicateSkip")}
              </button>
              <button
                type="button"
                className="primary"
                disabled={deciding}
                data-testid={`batch-duplicate-version-${item.id}`}
                onClick={() => onDuplicateDecision("add_version")}
              >
                {t("sources.batchDuplicateAddVersion")}
              </button>
            </div>
          ) : (
            <span
              className="badge neutral"
              data-testid={`batch-duplicate-decision-${item.id}`}
            >
              {item.duplicate.decision === "skip"
                ? t("sources.batchDuplicateSkipped")
                : t("sources.batchDuplicateAddedVersion")}
            </span>
          )}
        </div>
      ) : null}

      <div className="job-row">
        <div className="job-progress" aria-hidden="true">
          <span
            style={{
              width: `${Math.max(0, Math.min(100, item.progress))}%`,
            }}
          />
        </div>
        <span
          className="muted job-caption"
          data-testid={`batch-item-progress-${item.id}`}
        >
          {t("sources.batchItemProgress", {
            progress: formatNumber(item.progress, i18n.language),
            stage: stageText,
          })}
        </span>
      </div>

      {item.error && errorText ? (
        <div className="batch-item-error" role="alert">
          <p
            className="form-error"
            data-testid={`batch-item-error-${item.id}`}
          >
            {errorText}
          </p>
          {item.error.code === "source.ingestion_failed" ? (
            <TechnicalDetails>{item.error.message}</TechnicalDetails>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
