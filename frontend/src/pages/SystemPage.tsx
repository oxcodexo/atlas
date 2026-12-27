import type { TFunction } from "i18next";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  Activity,
  CheckCircle2,
  CircleAlert,
  ListChecks,
  RefreshCw,
  Router,
} from "lucide-react";

import {
  getAudit,
  getBackups,
  getDoctor,
  getHealth,
  getPendingReviewCount,
  getUsage,
  runDoctor,
  type AuditEntry,
  type BackupSnapshot,
  type BackupStatus,
  type DoctorCheck,
  type DoctorSnapshot,
  type HealthSnapshot,
  type ServiceHealth,
  type ServiceStatus,
  type UsageSummary,
} from "../api";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { OpenAtlasLink } from "../components/OpenAtlasLink";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Notice } from "../components/ui/notice";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { isLoopbackOrigin } from "../controlUi";
import { translateApiError, translateCode } from "../errors";
import { formatBytes, formatDate, formatNumber } from "../format";
import { hasTranslation } from "../i18n";
import {
  eyebrowClass,
  hintClass,
  mutedClass,
  sectionTitleClass,
} from "../lib/styles";
import { cn } from "../lib/utils";
import {
  COURSE_CODES,
  KINDS,
  SENSITIVITIES,
  SOURCE_FILTER_STATUSES,
  courseDescription,
  kindLabel,
  sensitivityLabel,
  statusLabel as sourceStatusLabel,
} from "../sources";
import {
  WIKI_STATUSES,
  WIKI_TYPES,
  statusLabel as wikiStatusLabel,
  typeLabel as wikiTypeLabel,
} from "../wiki";

const SERVICE_ORDER = ["api", "database", "worker", "gateway", "router"];

const DOCTOR_CHECK_KEYS = ["chat", "tool_call", "json", "embedding", "dimension"];

type StatusStyle = {
  badge: "success" | "warning" | "destructive";
  banner: string;
  border: string;
};

const STATUS_STYLES: Record<ServiceStatus, StatusStyle> = {
  ok: {
    badge: "success",
    banner: "border-success/40 bg-success-soft text-success",
    border: "border-l-success",
  },
  degraded: {
    badge: "warning",
    banner: "border-warning/40 bg-warning-soft text-warning",
    border: "border-l-warning",
  },
  down: {
    badge: "destructive",
    banner: "border-destructive/40 bg-destructive-soft text-destructive",
    border: "border-l-destructive",
  },
};

const metaListClass =
  "m-0 grid min-w-0 grid-cols-[minmax(0,auto)_minmax(0,1fr)] gap-x-3 gap-y-1.5 border-t border-border pt-3 text-xs";
const metaTermClass = "min-w-0 break-words text-muted-foreground";
const metaValueClass =
  "m-0 min-w-0 break-words text-right font-semibold text-foreground [overflow-wrap:anywhere]";

type AuditDetailRow = { label: string; value: string };

function isOneOf<T extends string>(
  values: readonly T[],
  value: string,
): value is T {
  return (values as readonly string[]).includes(value);
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function backupStatusTone(status: BackupStatus): ServiceStatus {
  if (status === "succeeded") {
    return "ok";
  }
  if (status === "failed") {
    return "down";
  }
  return "degraded";
}

function auditActionLabel(t: TFunction, action: string): string {
  return translateCode(`system.audit.action.${action}`, undefined, action, t);
}

function auditFieldLabel(t: TFunction, field: string): string {
  return translateCode(`system.audit.field.${field}`, undefined, field, t);
}

function auditFieldValue(
  t: TFunction,
  field: string,
  value: unknown,
): string {
  if (typeof value !== "string") {
    return value === null || value === undefined ? "—" : String(value);
  }
  if (field === "course" && isOneOf(COURSE_CODES, value)) {
    return courseDescription(t, value);
  }
  if (field === "kind" && isOneOf(KINDS, value)) {
    return kindLabel(t, value);
  }
  if (field === "sensitivity" && isOneOf(SENSITIVITIES, value)) {
    return sensitivityLabel(t, value);
  }
  return value;
}

function auditResourceTitle(details: Record<string, unknown>): string | null {
  if (typeof details.title === "string" && details.title.trim() !== "") {
    return details.title;
  }
  const after = asRecord(details.after);
  if (after && typeof after.title === "string" && after.title.trim() !== "") {
    return after.title;
  }
  const versions = details.versions;
  if (Array.isArray(versions) && versions.length > 0) {
    const first = asRecord(versions[0]);
    if (first && typeof first.title === "string" && first.title.trim() !== "") {
      return first.title;
    }
  }
  return null;
}

function auditChangedFields(
  t: TFunction,
  details: Record<string, unknown>,
): string | null {
  const fields = details.changed_fields;
  if (!Array.isArray(fields)) {
    return null;
  }
  const labels = fields
    .filter((field): field is string => typeof field === "string")
    .map((field) => auditFieldLabel(t, field));
  return labels.length > 0 ? labels.join(", ") : null;
}

function auditDetailRows(
  t: TFunction,
  language: string,
  action: string,
  details: Record<string, unknown>,
): AuditDetailRow[] {
  const rows: AuditDetailRow[] = [];
  function add(labelKey: string, value: string) {
    if (value.trim() === "") {
      return;
    }
    rows.push({ label: t(labelKey), value });
  }

  if (action === "source.metadata_update") {
    const before = asRecord(details.before);
    const after = asRecord(details.after);
    const fields = Array.isArray(details.changed_fields)
      ? details.changed_fields.filter(
          (field): field is string => typeof field === "string",
        )
      : [];
    if (before && after) {
      for (const field of fields) {
        rows.push({
          label: auditFieldLabel(t, field),
          value: `${auditFieldValue(t, field, before[field])} → ${auditFieldValue(t, field, after[field])}`,
        });
      }
    }
  } else if (action === "source.trash" || action === "source.restore") {
    const versions = Array.isArray(details.versions) ? details.versions : [];
    const statuses = versions.flatMap((value) => {
      const version = asRecord(value);
      if (!version || typeof version.status !== "string") {
        return [];
      }
      const status = isOneOf(SOURCE_FILTER_STATUSES, version.status)
        ? sourceStatusLabel(t, version.status)
        : version.status;
      return typeof version.version === "number"
        ? [`v${formatNumber(version.version, language)} ${status}`]
        : [status];
    });
    add("system.audit.detail.versionStatuses", statuses.join(" · "));
    if (
      action === "source.restore" &&
      Array.isArray(details.requeued_source_ids)
    ) {
      add(
        "system.audit.detail.requeued",
        formatNumber(details.requeued_source_ids.length, language),
      );
    }
  } else if (action === "source.purge") {
    const countFields = [
      ["versions_removed", "system.audit.detail.versionsRemoved"],
      ["pages_removed", "system.audit.detail.pagesRemoved"],
      ["chunks_removed", "system.audit.detail.chunksRemoved"],
      ["embeddings_removed", "system.audit.detail.embeddingsRemoved"],
    ] as const;
    for (const [key, labelKey] of countFields) {
      const count = details[key];
      if (typeof count === "number") {
        add(labelKey, formatNumber(count, language));
      }
    }
    if (Array.isArray(details.stored_files) && details.stored_files.length > 0) {
      const deleted = details.stored_files.filter(
        (item) => asRecord(item)?.deleted === true,
      ).length;
      add(
        "system.audit.detail.storedFiles",
        t("system.audit.detail.storedFilesValue", {
          deleted: formatNumber(deleted, language),
          total: formatNumber(details.stored_files.length, language),
        }),
      );
    }
    const wikiPage = asRecord(details.wiki_page);
    if (wikiPage) {
      const pathValue =
        typeof wikiPage.path === "string" && wikiPage.path
          ? wikiPage.path
          : typeof wikiPage.id === "string"
            ? wikiPage.id
            : "";
      const commit =
        typeof wikiPage.commit === "string"
          ? wikiPage.commit.slice(0, 12)
          : "";
      if (pathValue) {
        add(
          "system.audit.detail.wikiPage",
          commit ? `${pathValue} · ${commit}` : pathValue,
        );
      }
    }
  } else if (action === "wiki.page.delete") {
    add(
      "system.audit.detail.path",
      typeof details.path === "string" ? details.path : "",
    );
    if (typeof details.course === "string") {
      add(
        "system.audit.detail.course",
        isOneOf(COURSE_CODES, details.course)
          ? courseDescription(t, details.course)
          : details.course,
      );
    }
    if (typeof details.type === "string") {
      add(
        "system.audit.detail.pageType",
        isOneOf(WIKI_TYPES, details.type)
          ? wikiTypeLabel(t, details.type)
          : details.type,
      );
    }
    if (typeof details.previous_status === "string") {
      add(
        "system.audit.detail.previousStatus",
        isOneOf(WIKI_STATUSES, details.previous_status)
          ? wikiStatusLabel(t, details.previous_status)
          : details.previous_status,
      );
    }
    if (typeof details.commit === "string") {
      add("system.audit.detail.commit", details.commit.slice(0, 12));
    }
    if (Array.isArray(details.aliases)) {
      add(
        "system.audit.detail.aliases",
        details.aliases
          .filter((alias): alias is string => typeof alias === "string")
          .join(", "),
      );
    }
    if (Array.isArray(details.incoming_links)) {
      const links = details.incoming_links.flatMap((item) => {
        const link = asRecord(item);
        if (!link) {
          return [];
        }
        if (typeof link.title === "string" && link.title) {
          return [link.title];
        }
        return typeof link.id === "string" && link.id ? [link.id] : [];
      });
      add("system.audit.detail.incomingLinks", links.join(", "));
    }
    if (Array.isArray(details.withdrawn_review_ids)) {
      add(
        "system.audit.detail.withdrawnReviews",
        formatNumber(details.withdrawn_review_ids.length, language),
      );
    }
  }

  if (typeof details.reason === "string" && details.reason.trim() !== "") {
    rows.push({
      label: t("system.audit.detail.reason"),
      value: details.reason,
    });
  }

  return rows;
}

export function SystemPage() {
  const { t, i18n } = useTranslation();
  const [health, setHealth] = useState<HealthSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [doctor, setDoctor] = useState<DoctorSnapshot | null>(null);
  const [doctorError, setDoctorError] = useState<string | null>(null);
  const [runningDoctor, setRunningDoctor] = useState(false);

  const [backups, setBackups] = useState<BackupSnapshot | null>(null);
  const [backupsError, setBackupsError] = useState<string | null>(null);
  const [audit, setAudit] = useState<AuditEntry[] | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [usageError, setUsageError] = useState<string | null>(null);
  const [pendingCount, setPendingCount] = useState<number | null>(null);
  const [pendingError, setPendingError] = useState<string | null>(null);
  const showRouter = isLoopbackOrigin();

  const load = useCallback(async () => {
    try {
      const snapshot = await getHealth();
      setHealth(snapshot);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "system.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  const loadDoctor = useCallback(async () => {
    try {
      const snapshot = await getDoctor();
      setDoctor(snapshot);
      setDoctorError(null);
    } catch (caught) {
      setDoctorError(translateApiError(caught, t, "system.doctorLoadFailed"));
    }
  }, [t]);

  const loadOperations = useCallback(async () => {
    const [backupResult, auditResult, usageResult] = await Promise.allSettled([
      getBackups(),
      getAudit(10),
      getUsage(30),
    ]);
    if (backupResult.status === "fulfilled") {
      setBackups(backupResult.value);
      setBackupsError(null);
    } else {
      setBackupsError(
        translateApiError(backupResult.reason, t, "system.backupsLoadFailed"),
      );
    }
    if (auditResult.status === "fulfilled") {
      setAudit(auditResult.value.items);
      setAuditError(null);
    } else {
      setAuditError(
        translateApiError(auditResult.reason, t, "system.auditLoadFailed"),
      );
    }
    if (usageResult.status === "fulfilled") {
      setUsage(usageResult.value);
      setUsageError(null);
    } else {
      setUsageError(
        translateApiError(usageResult.reason, t, "system.usageLoadFailed"),
      );
    }
  }, [t]);

  const loadPendingApprovals = useCallback(async () => {
    try {
      const approvals = await getPendingReviewCount();
      setPendingCount(approvals.pending_count);
      setPendingError(null);
    } catch (caught) {
      setPendingError(
        translateApiError(caught, t, "system.approvalsLoadFailed"),
      );
    }
  }, [t]);

  useEffect(() => {
    void load();
    void loadDoctor();
    void loadOperations();
    void loadPendingApprovals();
    const timer = window.setInterval(() => {
      void load();
      void loadOperations();
      void loadPendingApprovals();
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [load, loadDoctor, loadOperations, loadPendingApprovals]);

  async function handleRunDoctor() {
    setRunningDoctor(true);
    try {
      const snapshot = await runDoctor();
      setDoctor(snapshot);
      setDoctorError(null);
    } catch (caught) {
      setDoctorError(translateApiError(caught, t, "system.doctorRunFailed"));
    } finally {
      setRunningDoctor(false);
    }
  }

  return (
    <section
      className="grid min-w-0 grid-cols-1 gap-6"
      data-testid="system-page"
    >
      <header className="flex min-w-0 flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className={eyebrowClass}>{t("system.eyebrow")}</p>
          <h1 className="m-0 break-words text-3xl font-extrabold tracking-[-0.03em] text-foreground sm:text-4xl">
            {t("system.title")}
          </h1>
          <p className={mutedClass}>{t("system.lead")}</p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start sm:self-auto"
          data-testid="system-check-now"
          onClick={() => void load()}
        >
          <RefreshCw aria-hidden="true" />
          {t("system.checkNow")}
        </Button>
      </header>

      <Card
        className="grid min-w-0 grid-cols-1 gap-4 border-primary/25 bg-accent/20 p-4 sm:p-5"
        data-testid="system-quick-links"
      >
        <div className="flex min-w-0 items-center gap-3">
          <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground shadow-sm ring-1 ring-inset ring-primary-foreground/15">
            <ListChecks className="size-4" aria-hidden="true" />
          </span>
          <h2 className={sectionTitleClass}>{t("system.quickLinks")}</h2>
        </div>

        <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-2">
          <OpenAtlasLink
            testId="system-open-atlas"
            variant="outline"
            size="sm"
            className="h-auto min-h-9 min-w-0 justify-start px-3 py-2"
          />
          <Button
            asChild
            variant="outline"
            size="sm"
            className="h-auto min-h-9 min-w-0 justify-between px-3 py-2 text-left"
          >
            <Link
              to="/system/approvals"
              className="min-w-0"
              data-testid="system-approvals-link"
            >
              <span className="inline-flex min-w-0 items-center gap-2">
                <Activity aria-hidden="true" />
                <span className="min-w-0 truncate">
                  {t("system.approvalsLink")}
                </span>
              </span>
              <Badge
                variant={
                  pendingCount !== null && pendingCount > 0
                    ? "warning"
                    : "muted"
                }
                className="shrink-0"
                data-testid="pending-approvals-badge"
              >
                {pendingCount === null
                  ? "…"
                  : formatNumber(pendingCount, i18n.language)}
              </Badge>
            </Link>
          </Button>
          {showRouter ? (
            <Button
              asChild
              variant="outline"
              size="sm"
              className="h-auto min-h-9 min-w-0 justify-start px-3 py-2"
            >
              <a
                className="min-w-0"
                data-testid="system-open-router"
                href="http://127.0.0.1:20128"
                target="_blank"
                rel="noreferrer"
              >
                <Router aria-hidden="true" />
                <span className="min-w-0 truncate">
                  {t("system.openRouter")}
                </span>
              </a>
            </Button>
          ) : null}
        </div>

        {pendingError ? (
          <ErrorState
            message={pendingError}
            testId="pending-approvals-error"
          />
        ) : null}

        <Notice variant="warning" testId="chat-cloud-warning">
          {t("sensitivity.chatWarning")}
        </Notice>
      </Card>

      {loading && health === null ? (
        <LoadingState label={t("system.checking")} testId="system-loading" />
      ) : null}
      {error ? <ErrorState message={error} testId="system-error" /> : null}

      {health ? (
        <section
          className="grid min-w-0 grid-cols-1 gap-4"
          aria-label={t("system.title")}
        >
          <StatusBanner
            tone={health.overall_status}
            testId="health-overall"
            metaTestId="health-timestamp"
            meta={t("system.checkedAt", {
              date: formatDate(health.checked_at, i18n.language),
            })}
          >
            {t("system.overall", {
              status: t(`system.status.${health.overall_status}`),
            })}
          </StatusBanner>

          <div className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[
              ...SERVICE_ORDER,
              ...(health.services.backup ? ["backup"] : []),
            ].map((key) => (
              <ServiceCard
                key={key}
                name={key}
                service={health.services[key]}
              />
            ))}
          </div>
        </section>
      ) : null}

      <section
        className="grid min-w-0 grid-cols-1 gap-4 border-t border-border pt-6"
        data-testid="doctor-panel"
      >
        <header className="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0 max-w-3xl space-y-1.5">
            <p className={eyebrowClass}>{t("system.modelsEyebrow")}</p>
            <h2 className="m-0 break-words text-2xl font-bold tracking-[-0.025em] text-foreground sm:text-3xl">
              {t("system.doctorTitle")}
            </h2>
            <p className={mutedClass}>{t("system.doctorLead")}</p>
          </div>
          <Button
            type="button"
            size="sm"
            className="self-start sm:self-auto"
            data-testid="doctor-run"
            onClick={() => void handleRunDoctor()}
            disabled={runningDoctor}
            aria-busy={runningDoctor}
          >
            <CheckCircle2 aria-hidden="true" />
            {runningDoctor
              ? t("system.doctorRunning")
              : t("system.runDoctor")}
          </Button>
        </header>

        {doctorError ? (
          <ErrorState message={doctorError} testId="doctor-error" />
        ) : null}

        {doctor === null && doctorError === null ? (
          <LoadingState
            label={t("system.doctorLoading")}
            testId="doctor-loading"
          />
        ) : null}

        {doctor !== null && doctor.run === null ? (
          <EmptyState
            title={t("system.doctorNone")}
            testId="doctor-empty"
          />
        ) : null}

        {doctor?.run ? (
          <>
            <StatusBanner
              tone={doctor.run.status === "passed" ? "ok" : "down"}
              statusTestId="doctor-run-status"
              metaTestId="doctor-run-timestamp"
              meta={t("system.runAt", {
                date: formatDate(doctor.run.finished_at, i18n.language),
              })}
            >
              {t("system.lastDoctor", {
                status:
                  doctor.run.status === "passed"
                    ? t("system.doctorPassed")
                    : t("system.doctorFailed"),
              })}
            </StatusBanner>

            <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
              <Card className="grid min-w-0 content-start gap-3 p-4">
                <h3 className={sectionTitleClass}>
                  {t("system.pinnedConfig")}
                </h3>
                {doctor.pinned ? (
                  <dl className={metaListClass}>
                    <dt className={metaTermClass}>{t("system.chatModel")}</dt>
                    <dd className={metaValueClass}>
                      {doctor.pinned.chat_model}
                    </dd>
                    <dt className={metaTermClass}>
                      {t("system.embeddingModel")}
                    </dt>
                    <dd className={metaValueClass}>
                      {doctor.pinned.embedding_model}
                    </dd>
                    <dt className={metaTermClass}>
                      {t("system.pinnedDimension")}
                    </dt>
                    <dd
                      className={metaValueClass}
                      data-testid="pinned-dimension"
                    >
                      {formatNumber(
                        doctor.pinned.embedding_dimension,
                        i18n.language,
                      )}
                    </dd>
                    <dt className={metaTermClass}>{t("system.pinnedAt")}</dt>
                    <dd className={metaValueClass}>
                      {formatDate(doctor.pinned.checked_at, i18n.language)}
                    </dd>
                  </dl>
                ) : (
                  <p className={hintClass}>{t("system.noPinned")}</p>
                )}
              </Card>

              <Card className="grid min-w-0 content-start gap-3 bg-muted/20 p-4">
                <h3 className={sectionTitleClass}>
                  {t("system.summary")}
                </h3>
                <p className={hintClass}>
                  {t("system.checksPassed", {
                    passed: formatNumber(
                      doctor.run.checks.filter(
                        (check) => check.status === "pass",
                      ).length,
                      i18n.language,
                    ),
                    total: formatNumber(
                      doctor.run.checks.length,
                      i18n.language,
                    ),
                  })}
                </p>
                <p className={hintClass}>
                  {doctor.run.checks.some((check) => check.status === "fail")
                    ? t("system.fixFailures")
                    : t("system.allUsable")}
                </p>
              </Card>
            </div>

            <div className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {doctor.run.checks.map((check) => (
                <DoctorCheckCard key={check.key} check={check} />
              ))}
            </div>
          </>
        ) : null}
      </section>

      <section
        className="grid min-w-0 grid-cols-1 gap-4 border-t border-border pt-6"
        data-testid="backups-panel"
      >
        <header className="min-w-0 max-w-3xl space-y-1.5">
          <p className={eyebrowClass}>{t("system.recoveryEyebrow")}</p>
          <h2 className="m-0 break-words text-2xl font-bold tracking-[-0.025em] text-foreground sm:text-3xl">
            {t("system.backupsTitle")}
          </h2>
          <p className={mutedClass}>{t("system.backupsLead")}</p>
        </header>

        {backupsError ? (
          <ErrorState
            message={backupsError}
            testId="system-operations-error"
          />
        ) : null}

        {backups === null && backupsError === null ? (
          <LoadingState
            label={t("system.backupsLoading")}
            testId="backups-loading"
          />
        ) : null}

        {backups !== null && backups.latest === null ? (
          <EmptyState
            title={t("system.backupsNone")}
            testId="backups-empty"
          />
        ) : null}

        {backups?.latest ? (
          <>
            <StatusBanner
              tone={backupStatusTone(backups.latest.status)}
              statusTestId="backup-status"
              metaTestId="backup-timestamp"
              meta={formatDate(
                backups.latest.finished_at ?? backups.latest.created_at,
                i18n.language,
              )}
            >
              {t("system.lastBackup", {
                status: t(`system.backupStatus.${backups.latest.status}`),
              })}
            </StatusBanner>

            <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-2">
              <Card className="grid min-w-0 content-start gap-3 p-4">
                <h3 className={sectionTitleClass}>
                  {t("system.backupDetails")}
                </h3>
                <dl className={metaListClass}>
                  <dt className={metaTermClass}>{t("system.backupSize")}</dt>
                  <dd className={metaValueClass} data-testid="backup-size">
                    {backups.latest.size_bytes === null
                      ? t("system.unknown")
                      : formatBytes(
                          backups.latest.size_bytes,
                          i18n.language,
                          t,
                        )}
                  </dd>
                  <dt className={metaTermClass}>
                    {t("system.backupTrigger")}
                  </dt>
                  <dd className={metaValueClass}>{backups.latest.trigger}</dd>
                  <dt className={metaTermClass}>
                    {t("system.backupRetention")}
                  </dt>
                  <dd className={metaValueClass}>
                    {t("system.retentionPolicy", {
                      daily: formatNumber(
                        backups.retention.daily,
                        i18n.language,
                      ),
                      weekly: formatNumber(
                        backups.retention.weekly,
                        i18n.language,
                      ),
                      monthly: formatNumber(
                        backups.retention.monthly,
                        i18n.language,
                      ),
                    })}
                  </dd>
                  <dt className={metaTermClass}>
                    {t("system.backupConfigured")}
                  </dt>
                  <dd className={metaValueClass}>
                    {backups.configured
                      ? t("system.configuredYes")
                      : t("system.configuredNo")}
                  </dd>
                </dl>
                {backups.latest.error ? (
                  <ErrorState message={backups.latest.error} />
                ) : null}
              </Card>

              <Card className="grid min-w-0 content-start gap-3 p-4">
                <h3 className={sectionTitleClass}>
                  {t("system.lastRestoreTest")}
                </h3>
                {backups.last_restore_test ? (
                  <>
                    <dl className={metaListClass}>
                      <dt className={metaTermClass}>
                        {t("system.restoreStatus")}
                      </dt>
                      <dd className={metaValueClass}>
                        <Badge
                          variant={
                            STATUS_STYLES[
                              backupStatusTone(
                                backups.last_restore_test.status,
                              )
                            ].badge
                          }
                          data-testid="restore-test-status"
                        >
                          {t(
                            `system.restoreStatusValue.${backups.last_restore_test.status}`,
                          )}
                        </Badge>
                      </dd>
                      <dt className={metaTermClass}>
                        {t("system.restoreWhen")}
                      </dt>
                      <dd className={metaValueClass}>
                        {formatDate(
                          backups.last_restore_test.finished_at ??
                            backups.last_restore_test.created_at,
                          i18n.language,
                        )}
                      </dd>
                    </dl>
                    {backups.last_restore_test.error ? (
                      <ErrorState message={backups.last_restore_test.error} />
                    ) : null}
                    {backups.last_successful_restore_test &&
                    backups.last_successful_restore_test.id !==
                      backups.last_restore_test.id ? (
                      <p
                        className="m-0 min-w-0 break-words text-xs text-muted-foreground [overflow-wrap:anywhere]"
                        data-testid="last-successful-restore"
                      >
                        {t("system.lastSuccessfulRestore", {
                          date: formatDate(
                            backups.last_successful_restore_test.finished_at ??
                              backups.last_successful_restore_test.created_at,
                            i18n.language,
                          ),
                        })}
                      </p>
                    ) : null}
                  </>
                ) : (
                  <p className={hintClass}>{t("system.restoreTestNone")}</p>
                )}
              </Card>
            </div>
          </>
        ) : null}

        <div className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">
          <Card
            className="grid min-w-0 content-start gap-4 p-4"
            data-testid="usage-panel"
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
                <Activity className="size-4" aria-hidden="true" />
              </span>
              <h3 className={sectionTitleClass}>{t("system.usageTitle")}</h3>
            </div>
            {usageError ? (
              <ErrorState message={usageError} testId="usage-error" />
            ) : null}
            {usage ? (
              <dl className="m-0 grid min-w-0 grid-cols-2 gap-2.5 text-xs">
                <div className="grid min-w-0 gap-1 rounded-lg border border-border bg-muted/30 p-3">
                  <dt className="min-w-0 break-words text-muted-foreground">
                    {t("system.usageCalls")}
                  </dt>
                  <dd className="m-0 min-w-0 break-words text-base font-bold tracking-[-0.02em] text-foreground [overflow-wrap:anywhere]">
                    {formatNumber(usage.summary.calls, i18n.language)}
                  </dd>
                </div>
                <div className="grid min-w-0 gap-1 rounded-lg border border-border bg-muted/30 p-3">
                  <dt className="min-w-0 break-words text-muted-foreground">
                    {t("system.usageTokens")}
                  </dt>
                  <dd className="m-0 min-w-0 break-words text-base font-bold tracking-[-0.02em] text-foreground [overflow-wrap:anywhere]">
                    {formatNumber(usage.summary.total_tokens, i18n.language)}
                  </dd>
                </div>
                <div className="grid min-w-0 gap-1 rounded-lg border border-border bg-muted/30 p-3">
                  <dt className="min-w-0 break-words text-muted-foreground">
                    {t("system.usageLatency")}
                  </dt>
                  <dd className="m-0 min-w-0 break-words text-base font-bold tracking-[-0.02em] text-foreground [overflow-wrap:anywhere]">
                    {formatNumber(
                      usage.summary.average_latency_ms,
                      i18n.language,
                    )}{" "}
                    ms
                  </dd>
                </div>
                <div className="grid min-w-0 gap-1 rounded-lg border border-border bg-muted/30 p-3">
                  <dt className="min-w-0 break-words text-muted-foreground">
                    {t("system.usageCost")}
                  </dt>
                  <dd
                    className="m-0 min-w-0 break-words text-base font-bold tracking-[-0.02em] text-foreground [overflow-wrap:anywhere]"
                    data-testid="usage-cost"
                  >
                    {usage.summary.estimated_cost_usd === null
                      ? t("system.costUnavailable")
                      : `$${usage.summary.estimated_cost_usd.toFixed(4)}`}
                  </dd>
                </div>
              </dl>
            ) : usageError === null ? (
              <LoadingState
                label={t("system.usageLoading")}
                testId="usage-loading"
              />
            ) : null}
          </Card>

          <Card
            className="grid min-w-0 content-start gap-4 p-4"
            data-testid="audit-panel"
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
                <CircleAlert className="size-4" aria-hidden="true" />
              </span>
              <h3 className={sectionTitleClass}>{t("system.auditTitle")}</h3>
            </div>
            {auditError ? (
              <ErrorState message={auditError} testId="system-audit-error" />
            ) : null}
            {audit === null ? (
              auditError === null ? (
                <LoadingState
                  label={t("system.auditLoading")}
                  testId="system-audit-loading"
                />
              ) : null
            ) : audit.length === 0 ? (
              auditError === null ? (
                <EmptyState
                  title={t("system.auditEmpty")}
                  testId="system-audit-empty"
                  className="py-6"
                />
              ) : null
            ) : (
              <ul
                className="m-0 grid min-w-0 list-none gap-2 p-0"
                data-testid="system-audit-list"
              >
                {audit.map((entry) => {
                  const details = entry.details ?? {};
                  const label = auditActionLabel(t, entry.action);
                  const resource = auditResourceTitle(details);
                  const changed = auditChangedFields(t, details);
                  const detailRows = auditDetailRows(
                    t,
                    i18n.language,
                    entry.action,
                    details,
                  );
                  return (
                    <li
                      key={entry.id}
                      className="grid min-w-0 gap-2 rounded-lg border border-border bg-background/60 px-3 py-2.5"
                      data-testid={`system-audit-entry-${entry.id}`}
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <strong className="min-w-0 break-words text-xs font-semibold text-foreground [overflow-wrap:anywhere]">
                          {label}
                        </strong>
                        {label !== entry.action ? (
                          <code className="max-w-full break-all rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                            {entry.action}
                          </code>
                        ) : null}
                      </div>
                      {resource || changed ? (
                        <p className={hintClass}>
                          {resource ? (
                            <span className="font-medium text-foreground [overflow-wrap:anywhere]">
                              {resource}
                            </span>
                          ) : null}
                          {resource && changed ? (
                            <span aria-hidden="true"> · </span>
                          ) : null}
                          {changed
                            ? t("system.audit.changedFields", {
                                fields: changed,
                              })
                            : null}
                        </p>
                      ) : null}
                      {detailRows.length > 0 ? (
                        <dl
                          className="m-0 grid min-w-0 gap-1 text-[11px]"
                          data-testid={`system-audit-details-${entry.id}`}
                        >
                          {detailRows.map((row, index) => (
                            <div
                              key={`${row.label}-${index}`}
                              className="grid min-w-0 gap-x-3 gap-y-0.5 rounded-md bg-muted/40 px-2.5 py-1.5 sm:grid-cols-[minmax(6rem,auto)_minmax(0,1fr)]"
                            >
                              <dt className="min-w-0 break-words font-medium text-muted-foreground">
                                {row.label}
                              </dt>
                              <dd className="m-0 min-w-0 break-words text-foreground [overflow-wrap:anywhere]">
                                {row.value}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      ) : null}
                      <span className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] text-muted-foreground">
                        <span className="min-w-0 break-words [overflow-wrap:anywhere]">
                          {entry.actor}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span>
                          {formatDate(entry.created_at, i18n.language)}
                        </span>
                        {entry.target_id ? (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="min-w-0 break-all">
                              {entry.target_type}:{" "}
                              <code className="font-mono">
                                {entry.target_id}
                              </code>
                            </span>
                          </>
                        ) : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </section>
    </section>
  );
}

function StatusBanner({
  tone,
  testId,
  statusTestId,
  meta,
  metaTestId,
  children,
}: {
  tone: ServiceStatus;
  testId?: string;
  statusTestId?: string;
  meta: string;
  metaTestId: string;
  children: ReactNode;
}) {
  return (
    <div
      role="status"
      data-testid={testId}
      className={cn(
        "flex min-w-0 flex-col gap-1.5 rounded-xl border px-4 py-3 text-sm shadow-sm sm:flex-row sm:items-center sm:justify-between",
        STATUS_STYLES[tone].banner,
      )}
    >
      <div className="flex min-w-0 items-center gap-2.5 font-semibold">
        <span
          className="size-2.5 shrink-0 rounded-full bg-current"
          aria-hidden="true"
        />
        <strong
          className="min-w-0 break-words [overflow-wrap:anywhere]"
          data-testid={statusTestId}
        >
          {children}
        </strong>
      </div>
      <span
        className="min-w-0 break-words text-xs font-medium [overflow-wrap:anywhere]"
        data-testid={metaTestId}
      >
        {meta}
      </span>
    </div>
  );
}

function ServiceCard({
  name,
  service,
}: {
  name: string;
  service: ServiceHealth | undefined;
}) {
  const { t, i18n } = useTranslation();
  const status = service?.status ?? "down";
  const detail = service
    ? translateCode(service.code, service.params, service.detail, t)
    : t("system.noHealthData");

  return (
    <Card
      className={cn(
        "grid min-w-0 content-start gap-3 border-l-4 p-4",
        STATUS_STYLES[status].border,
      )}
      data-testid={`service-${name}`}
    >
      <div className="flex min-w-0 items-start justify-between gap-3">
        <h3 className={sectionTitleClass}>{t(`system.service.${name}`)}</h3>
        <Badge variant={STATUS_STYLES[status].badge} className="shrink-0">
          {t(`system.status.${status}`)}
        </Badge>
      </div>
      <p className={hintClass}>{detail}</p>
      <dl className={metaListClass}>
        {service?.latency_ms !== undefined ? (
          <>
            <dt className={metaTermClass}>{t("system.latency")}</dt>
            <dd className={metaValueClass}>
              {formatNumber(service.latency_ms, i18n.language)} ms
            </dd>
          </>
        ) : null}
        {service?.http_status !== undefined ? (
          <>
            <dt className={metaTermClass}>{t("system.http")}</dt>
            <dd className={metaValueClass}>
              {formatNumber(service.http_status, i18n.language)}
            </dd>
          </>
        ) : null}
        {service?.migration !== undefined ? (
          <>
            <dt className={metaTermClass}>{t("system.migration")}</dt>
            <dd className={metaValueClass}>
              {service.migration ?? t("system.migrationUnknown")}
            </dd>
          </>
        ) : null}
        {service?.worker_id ? (
          <>
            <dt className={metaTermClass}>{t("system.worker")}</dt>
            <dd className={metaValueClass}>{service.worker_id}</dd>
          </>
        ) : null}
        {service?.last_seen_at ? (
          <>
            <dt className={metaTermClass}>{t("system.lastSignal")}</dt>
            <dd className={metaValueClass}>
              {formatDate(service.last_seen_at, i18n.language)}
            </dd>
          </>
        ) : null}
      </dl>
    </Card>
  );
}

function DoctorCheckCard({ check }: { check: DoctorCheck }) {
  const { t, i18n } = useTranslation();
  const passed = check.status === "pass";
  const tone: ServiceStatus = passed ? "ok" : "down";
  const message = check.blocked
    ? check.code && hasTranslation(check.code)
      ? t("doctor.blocked", {
          reason: translateCode(check.code, check.params, check.message, t),
        })
      : check.message
    : translateCode(check.code, check.params, check.message, t);
  const label = DOCTOR_CHECK_KEYS.includes(check.key)
    ? t(`system.check.${check.key}`)
    : check.key;

  return (
    <Card
      className={cn(
        "grid min-w-0 content-start gap-3 border-l-4 p-4",
        STATUS_STYLES[tone].border,
      )}
      data-testid={`doctor-check-${check.key}`}
    >
      <div className="flex min-w-0 items-start justify-between gap-3">
        <h3 className={sectionTitleClass}>{label}</h3>
        <Badge variant={STATUS_STYLES[tone].badge} className="shrink-0">
          {passed ? t("system.check.pass") : t("system.check.fail")}
        </Badge>
      </div>
      <p className={hintClass}>{message}</p>
      {check.technical_detail ? (
        <TechnicalDetails>{check.technical_detail}</TechnicalDetails>
      ) : null}
      <dl className={metaListClass}>
        {check.model ? (
          <>
            <dt className={metaTermClass}>{t("system.model")}</dt>
            <dd className={metaValueClass}>{check.model}</dd>
          </>
        ) : null}
        <dt className={metaTermClass}>{t("system.latency")}</dt>
        <dd className={metaValueClass}>
          {formatNumber(check.latency_ms, i18n.language)} ms
        </dd>
        {check.dimension !== null && check.dimension !== undefined ? (
          <>
            <dt className={metaTermClass}>{t("system.dimension")}</dt>
            <dd className={metaValueClass}>
              {formatNumber(check.dimension, i18n.language)}
            </dd>
          </>
        ) : null}
        {check.code ? (
          <>
            <dt className={metaTermClass}>{t("system.code")}</dt>
            <dd className={metaValueClass}>
              <code className="break-all rounded bg-muted px-1.5 py-0.5 font-mono text-[11px]">
                {check.code}
              </code>
            </dd>
          </>
        ) : null}
      </dl>
    </Card>
  );
}
