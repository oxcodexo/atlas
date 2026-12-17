import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import {
  archiveSource,
  listSources,
  reingestSource,
  uploadSource,
  type Source,
  type SourceCourse,
  type SourceFormat,
  type SourceKind,
  type SourceSensitivity,
} from "../api";
import { SourceBatchPanel } from "../components/SourceBatchPanel";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { translateApiError } from "../errors";
import { formatBytes, formatNumber } from "../format";
import {
  COURSE_CODES,
  FORMATS,
  KINDS,
  SENSITIVITIES,
  SENSITIVITY_CLASS,
  SOURCE_STATUS_CLASS,
  courseDescription,
  formatLabel,
  isSourceInFlight,
  jobStatusLabel,
  kindLabel,
  sensitivityLabel,
  stageLabel,
  statusLabel,
} from "../sources";
import { usePolling } from "../usePolling";

export function SourcesPage() {
  const { t } = useTranslation();
  const [sources, setSources] = useState<Source[]>([]);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [kindFilter, setKindFilter] = useState<SourceKind | "all">("all");
  const [formatFilter, setFormatFilter] = useState<SourceFormat | "all">("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [course, setCourse] = useState<SourceCourse>("ada");
  const [kind, setKind] = useState<SourceKind>("slides");
  const [sensitivity, setSensitivity] = useState<SourceSensitivity>("course");
  const [uploading, setUploading] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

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

  const visibleSources = sources.filter(
    (source) =>
      (kindFilter === "all" || source.kind === kindFilter) &&
      (formatFilter === "all" || source.format === formatFilter),
  );

  async function handleUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (file === null) {
      setFormError(t("sources.fileRequired"));
      return;
    }
    setUploading(true);
    setFormError(null);
    try {
      await uploadSource({
        file,
        title: title.trim() || file.name,
        course,
        kind,
        sensitivity,
      });
      setFile(null);
      setTitle("");
      const input = form.querySelector<HTMLInputElement>('input[type="file"]');
      if (input) {
        input.value = "";
      }
      await load();
    } catch (caught) {
      setFormError(translateApiError(caught, t, "sources.uploadFailed"));
    } finally {
      setUploading(false);
    }
  }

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
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("sources.eyebrow")}</p>
          <h1>{t("sources.title")}</h1>
          <p className="muted">{t("sources.lead")}</p>
        </div>
      </header>

      <SourceBatchPanel onSourcesChanged={load} />

      <article className="panel">
        <h2>{t("sources.uploadTitle")}</h2>
        <form className="source-form" onSubmit={(event) => void handleUpload(event)}>
          <label>
            {t("sources.file")}
            <input
              type="file"
              accept=".pdf,.docx,.pptx,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            {t("sources.titleLabel")}
            <input
              type="text"
              value={title}
              maxLength={300}
              placeholder={t("sources.titlePlaceholder")}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            {t("sources.course")}
            <select
              value={course}
              onChange={(event) => setCourse(event.target.value as SourceCourse)}
            >
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("sources.kind")}
            <select
              data-testid="sources-kind"
              value={kind}
              onChange={(event) => setKind(event.target.value as SourceKind)}
            >
              {KINDS.map((item) => (
                <option key={item} value={item}>
                  {kindLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label className="form-span">
            {t("sources.sensitivity")}
            <select
              data-testid="sources-sensitivity"
              value={sensitivity}
              onChange={(event) => setSensitivity(event.target.value as SourceSensitivity)}
            >
              {SENSITIVITIES.map((item) => (
                <option key={item} value={item}>
                  {sensitivityLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          {sensitivity !== "course" ? (
            <p
              className="form-span sensitivity-note"
              data-testid="sources-sensitivity-warning"
            >
              {t("sensitivity.uploadWarning")}
            </p>
          ) : null}
          {formError ? (
            <p className="form-error form-span" role="alert">
              {formError}
            </p>
          ) : null}
          <div className="form-span form-actions">
            <button type="submit" className="primary" disabled={uploading}>
              {uploading ? t("sources.uploading") : t("sources.upload")}
            </button>
            <span className="muted">{t("sources.supported")}</span>
          </div>
        </form>
      </article>

      <div className="list-heading">
        <h2>{t("sources.listTitle")}</h2>
        <div className="list-filters">
          <label className="inline-check">
            {t("sources.kindFilter")}
            <select
              data-testid="sources-kind-filter"
              value={kindFilter}
              onChange={(event) =>
                setKindFilter(event.target.value as SourceKind | "all")
              }
            >
              <option value="all">{t("sources.allKinds")}</option>
              {KINDS.map((item) => (
                <option key={item} value={item}>
                  {kindLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-check">
            {t("sources.formatFilter")}
            <select
              data-testid="sources-format-filter"
              value={formatFilter}
              onChange={(event) =>
                setFormatFilter(event.target.value as SourceFormat | "all")
              }
            >
              <option value="all">{t("sources.allFormats")}</option>
              {FORMATS.map((format) => (
                <option key={format} value={format}>
                  {formatLabel(t, format)}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(event) => setIncludeArchived(event.target.checked)}
            />
            {t("sources.showArchived")}
          </label>
        </div>
      </div>

      {loading ? <p className="muted">{t("sources.loading")}</p> : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {!loading && sources.length === 0 ? (
        <article className="panel note">
          <p className="muted">{t("sources.empty")}</p>
        </article>
      ) : null}

      {!loading && sources.length > 0 && visibleSources.length === 0 ? (
        <article className="panel note" data-testid="sources-empty-filtered">
          <p className="muted">{t("sources.emptyFiltered")}</p>
        </article>
      ) : null}

      <div className="source-list">
        {visibleSources.map((source) => (
          <SourceCard
            key={source.id}
            source={source}
            busy={busyId === source.id}
            onReingest={() => void handleReingest(source)}
            onArchive={() => void handleArchive(source)}
          />
        ))}
      </div>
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
    <article className="panel source-card" data-testid={`source-${source.id}`}>
      <div className="source-card-main">
        <div>
          <div className="source-card-heading">
            <Link to={`/sources/${source.id}`} className="source-title">
              {source.title}
            </Link>
            <span
              className="badge neutral"
              data-testid={`source-kind-${source.id}`}
            >
              {kindLabel(t, source.kind)}
            </span>
            <span
              className="badge neutral"
              data-testid={`source-format-${source.id}`}
            >
              {formatLabel(t, source.format)}
            </span>
            <span
              className={`badge ${SENSITIVITY_CLASS[source.sensitivity]}`}
              data-testid={`source-sensitivity-${source.id}`}
            >
              {sensitivityLabel(t, source.sensitivity)}
            </span>
            <span className={`badge ${SOURCE_STATUS_CLASS[source.status]}`}>
              {statusLabel(t, source.status)}
            </span>
            {source.version > 1 ? (
              <span className="badge neutral">
                v{formatNumber(source.version, i18n.language)}
              </span>
            ) : null}
          </div>
          <p className="muted source-meta">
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
          <p className="muted source-file">
            <code>{source.filename}</code> · SHA-256{" "}
            <code>{source.sha256.slice(0, 12)}…</code>
          </p>
        </div>

        <div className="source-actions">
          <Link className="ghost" to={`/sources/${source.id}`}>
            {t("sources.open")}
          </Link>
          <button type="button" className="ghost" onClick={onReingest} disabled={busy || inFlight}>
            {busy ? "…" : t("sources.reingest")}
          </button>
          {source.status !== "archived" ? (
            <button type="button" className="ghost danger" onClick={onArchive} disabled={busy}>
              {t("sources.archive")}
            </button>
          ) : null}
        </div>
      </div>

      {job ? (
        <div className="job-row">
          <div className="job-progress" aria-hidden="true">
            <span style={{ width: `${job.progress}%` }} />
          </div>
          <span className="muted job-caption">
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
    </article>
  );
}
