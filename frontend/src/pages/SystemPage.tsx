import type { TFunction } from "i18next";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  Activity,
  CheckCircle2,
  CircleAlert,
  ListChecks,
  RefreshCw,
  Router,
  TriangleAlert,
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
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { isLoopbackOrigin } from "../controlUi";
import { translateApiError, translateCode } from "../errors";
import { formatBytes, formatDate, formatNumber } from "../format";
import { hasTranslation } from "../i18n";
import { cn } from "../lib/utils";

const SERVICE_ORDER = ["api", "database", "worker", "gateway", "router"];

const DOCTOR_CHECK_KEYS = ["chat", "tool_call", "json", "embedding", "dimension"];

const STATUS_BADGE: Record<
  ServiceStatus,
  "success" | "warning" | "destructive"
> = {
  ok: "success",
  degraded: "warning",
  down: "destructive",
};

const STATUS_BANNER: Record<ServiceStatus, string> = {
  ok: "border-success/40 bg-success-soft text-success",
  degraded: "border-warning/40 bg-warning-soft text-warning",
  down: "border-destructive/40 bg-destructive-soft text-destructive",
};

const STATUS_BORDER: Record<ServiceStatus, string> = {
  ok: "border-l-success",
  degraded: "border-l-warning",
  down: "border-l-destructive",
};

const eyebrowClass =
  "m-0 text-xs font-bold uppercase tracking-[0.18em] text-primary";
const mutedClass = "m-0 text-sm leading-relaxed text-muted-foreground";
const metaListClass =
  "m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 border-t border-border pt-2.5 text-xs";
const metaTermClass = "text-muted-foreground";
const metaValueClass =
  "m-0 break-all text-right font-medium text-foreground";

function auditActionLabel(t: TFunction, action: string): string {
  const key = `system.audit.action.${action}`;
  return hasTranslation(key) ? t(key) : action;
}

function auditFieldLabel(t: TFunction, field: string): string {
  const key = `system.audit.field.${field}`;
  return hasTranslation(key) ? t(key) : field;
}

function auditResourceTitle(details: Record<string, unknown>): string | null {
  if (typeof details.title === "string" && details.title.trim() !== "") {
    return details.title;
  }
  const versions = details.versions;
  if (Array.isArray(versions) && versions.length > 0) {
    const first = versions[0];
    if (
      typeof first === "object" &&
      first !== null &&
      "title" in first &&
      typeof (first as { title?: unknown }).title === "string"
    ) {
      return (first as { title: string }).title;
    }
  }
  const after = details.after;
  if (typeof after === "object" && after !== null) {
    const title = (after as Record<string, unknown>).title;
    if (typeof title === "string" && title.trim() !== "") {
      return title;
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

export function SystemPage() {
  const { t, i18n } = useTranslation();
  const [health, setHealth] = useState<HealthSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const [doctor, setDoctor] = useState<DoctorSnapshot | null>(null);
  const [doctorError, setDoctorError] = useState<string | null>(null);
  const [runningDoctor, setRunningDoctor] = useState(false);

  const [backups, setBackups] = useState<BackupSnapshot | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [pendingCount, setPendingCount] = useState<number | null>(null);
  const [pendingError, setPendingError] = useState<string | null>(null);
  const [operationsError, setOperationsError] = useState<string | null>(null);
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
    try {
      const [backupSnapshot, auditResponse, usageSnapshot] = await Promise.all([
        getBackups(),
        getAudit(10),
        getUsage(30),
      ]);
      setBackups(backupSnapshot);
      setAudit(auditResponse.items);
      setUsage(usageSnapshot);
      setOperationsError(null);
    } catch (caught) {
      setOperationsError(
        translateApiError(caught, t, "system.operationsLoadFailed"),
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

  const operationsLoading = backups === null && operationsError === null;

  return (
    <section className="grid gap-6" data-testid="system-page">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className={eyebrowClass}>{t("system.eyebrow")}</p>
          <h1 className="m-0 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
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

      <Card className="grid gap-4 p-5" data-testid="system-quick-links">
        <div className="flex items-center gap-2">
          <span className="grid size-8 place-items-center rounded-lg bg-accent text-accent-foreground">
            <ListChecks className="size-4" aria-hidden="true" />
          </span>
          <h2 className="m-0 text-base font-semibold tracking-tight text-foreground">
            {t("system.quickLinks")}
          </h2>
        </div>

        <div className="grid gap-2 sm:grid-cols-2">
          <OpenAtlasLink
            testId="system-open-atlas"
            variant="outline"
            size="sm"
            className="justify-start"
          />
          <Button
            asChild
            variant="outline"
            size="sm"
            className="h-auto justify-between px-3 py-2 text-left"
          >
            <Link to="/system/approvals" data-testid="system-approvals-link">
              <span className="inline-flex min-w-0 items-center gap-2">
                <Activity aria-hidden="true" />
                <span className="truncate">{t("system.approvalsLink")}</span>
              </span>
              <Badge
                variant={
                  pendingCount !== null && pendingCount > 0
                    ? "warning"
                    : "muted"
                }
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
              className="justify-start"
            >
              <a
                data-testid="system-open-router"
                href="http://127.0.0.1:20128"
                target="_blank"
                rel="noreferrer"
              >
                <Router aria-hidden="true" />
                <span className="truncate">{t("system.openRouter")}</span>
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

        <div className="flex items-start gap-2.5 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2.5 text-xs leading-relaxed text-warning">
          <TriangleAlert
            className="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          <p className="m-0" data-testid="chat-cloud-warning">
            {t("sensitivity.chatWarning")}
          </p>
        </div>
      </Card>

      {loading && health === null ? (
        <LoadingState label={t("system.checking")} testId="system-loading" />
      ) : null}
      {error ? <ErrorState message={error} testId="system-error" /> : null}

      {health ? (
        <section className="grid gap-4" aria-label={t("system.title")}>
          <div
            role="status"
            className={cn(
              "flex flex-col gap-1.5 rounded-xl border px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between",
              STATUS_BANNER[health.overall_status],
            )}
            data-testid="health-overall"
          >
            <div className="flex items-center gap-2 font-semibold">
              <span
                className="size-2.5 shrink-0 rounded-full bg-current"
                aria-hidden="true"
              />
              <span>
                {t("system.overall", {
                  status: t(`system.status.${health.overall_status}`),
                })}
              </span>
            </div>
            <span
              className="text-xs opacity-80"
              data-testid="health-timestamp"
            >
              {t("system.checkedAt", {
                date: formatDate(health.checked_at, i18n.language),
              })}
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[
              ...SERVICE_ORDER,
              ...(health.services.backup ? ["backup"] : []),
            ].map((key) => (
              <ServiceCard key={key} name={key} service={health.services[key]} />
            ))}
          </div>
        </section>
      ) : null}

      <section
        className="grid gap-4 border-t border-border pt-6"
        data-testid="doctor-panel"
      >
        <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0 max-w-3xl space-y-1.5">
            <p className={eyebrowClass}>{t("system.modelsEyebrow")}</p>
            <h2 className="m-0 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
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

        {doctor === null ? (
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
            <div
              role="status"
              className={cn(
                "flex flex-col gap-1.5 rounded-xl border px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between",
                doctor.run.status === "passed"
                  ? STATUS_BANNER.ok
                  : STATUS_BANNER.down,
              )}
            >
              <div className="flex items-center gap-2 font-semibold">
                <span
                  className="size-2.5 shrink-0 rounded-full bg-current"
                  aria-hidden="true"
                />
                <strong data-testid="doctor-run-status">
                  {t("system.lastDoctor", {
                    status:
                      doctor.run.status === "passed"
                        ? t("system.doctorPassed")
                        : t("system.doctorFailed"),
                  })}
                </strong>
              </div>
              <span
                className="text-xs opacity-80"
                data-testid="doctor-run-timestamp"
              >
                {t("system.runAt", {
                  date: formatDate(doctor.run.finished_at, i18n.language),
                })}
              </span>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <Card className="grid gap-2 p-4">
                <h3 className="m-0 text-sm font-semibold text-foreground">
                  {t("system.pinnedConfig")}
                </h3>
                {doctor.pinned ? (
                  <dl className={cn(metaListClass, "text-xs")}>
                    <dt className={metaTermClass}>{t("system.chatModel")}</dt>
                    <dd className={metaValueClass}>{doctor.pinned.chat_model}</dd>
                    <dt className={metaTermClass}>
                      {t("system.embeddingModel")}
                    </dt>
                    <dd className={metaValueClass}>
                      {doctor.pinned.embedding_model}
                    </dd>
                    <dt className={metaTermClass}>
                      {t("system.pinnedDimension")}
                    </dt>
                    <dd className={metaValueClass} data-testid="pinned-dimension">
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
                  <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                    {t("system.noPinned")}
                  </p>
                )}
              </Card>

              <Card className="grid content-start gap-2 p-4">
                <h3 className="m-0 text-sm font-semibold text-foreground">
                  {t("system.summary")}
                </h3>
                <p className="m-0 text-xs leading-relaxed text-muted-foreground">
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
                <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                  {doctor.run.checks.some((check) => check.status === "fail")
                    ? t("system.fixFailures")
                    : t("system.allUsable")}
                </p>
              </Card>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {doctor.run.checks.map((check) => (
                <DoctorCheckCard key={check.key} check={check} />
              ))}
            </div>
          </>
        ) : null}
      </section>

      <section
        className="grid gap-4 border-t border-border pt-6"
        data-testid="backups-panel"
      >
        <header className="min-w-0 max-w-3xl space-y-1.5">
          <p className={eyebrowClass}>{t("system.recoveryEyebrow")}</p>
          <h2 className="m-0 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            {t("system.backupsTitle")}
          </h2>
          <p className={mutedClass}>{t("system.backupsLead")}</p>
        </header>

        {operationsError ? (
          <ErrorState
            message={operationsError}
            testId="system-operations-error"
          />
        ) : null}

        {operationsLoading ? (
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
            <div
              role="status"
              className={cn(
                "flex flex-col gap-1.5 rounded-xl border px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between",
                backups.latest.status === "succeeded"
                  ? STATUS_BANNER.ok
                  : backups.latest.status === "failed"
                    ? STATUS_BANNER.down
                    : STATUS_BANNER.degraded,
              )}
            >
              <div className="flex items-center gap-2 font-semibold">
                <span
                  className="size-2.5 shrink-0 rounded-full bg-current"
                  aria-hidden="true"
                />
                <strong data-testid="backup-status">
                  {t("system.lastBackup", {
                    status: t(`system.backupStatus.${backups.latest.status}`),
                  })}
                </strong>
              </div>
              <span
                className="text-xs opacity-80"
                data-testid="backup-timestamp"
              >
                {formatDate(
                  backups.latest.finished_at ?? backups.latest.created_at,
                  i18n.language,
                )}
              </span>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <Card className="grid gap-2 p-4">
                <h3 className="m-0 text-sm font-semibold text-foreground">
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
                  <dt className={metaTermClass}>{t("system.backupTrigger")}</dt>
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

              <Card className="grid content-start gap-2 p-4">
                <h3 className="m-0 text-sm font-semibold text-foreground">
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
                            backups.last_restore_test.status === "succeeded"
                              ? "success"
                              : backups.last_restore_test.status === "failed"
                                ? "destructive"
                                : "warning"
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
                        className="m-0 text-xs text-muted-foreground"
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
                  <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                    {t("system.restoreTestNone")}
                  </p>
                )}
              </Card>
            </div>
          </>
        ) : null}

        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="grid content-start gap-3 p-4" data-testid="usage-panel">
            <div className="flex items-center gap-2">
              <span className="grid size-7 place-items-center rounded-md bg-accent text-accent-foreground">
                <Activity className="size-3.5" aria-hidden="true" />
              </span>
              <h3 className="m-0 text-sm font-semibold text-foreground">
                {t("system.usageTitle")}
              </h3>
            </div>
            {usage ? (
              <dl className="m-0 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div className="grid gap-0.5">
                  <dt className={metaTermClass}>{t("system.usageCalls")}</dt>
                  <dd className="m-0 text-base font-semibold text-foreground">
                    {formatNumber(usage.summary.calls, i18n.language)}
                  </dd>
                </div>
                <div className="grid gap-0.5">
                  <dt className={metaTermClass}>{t("system.usageTokens")}</dt>
                  <dd className="m-0 text-base font-semibold text-foreground">
                    {formatNumber(usage.summary.total_tokens, i18n.language)}
                  </dd>
                </div>
                <div className="grid gap-0.5">
                  <dt className={metaTermClass}>{t("system.usageLatency")}</dt>
                  <dd className="m-0 text-base font-semibold text-foreground">
                    {formatNumber(
                      usage.summary.average_latency_ms,
                      i18n.language,
                    )}{" "}
                    ms
                  </dd>
                </div>
                <div className="grid gap-0.5">
                  <dt className={metaTermClass}>{t("system.usageCost")}</dt>
                  <dd
                    className="m-0 break-words text-base font-semibold text-foreground"
                    data-testid="usage-cost"
                  >
                    {usage.summary.estimated_cost_usd === null
                      ? t("system.costUnavailable")
                      : `$${usage.summary.estimated_cost_usd.toFixed(4)}`}
                  </dd>
                </div>
              </dl>
            ) : operationsLoading ? (
              <LoadingState
                label={t("system.usageLoading")}
                testId="usage-loading"
              />
            ) : null}
          </Card>

          <Card className="grid content-start gap-3 p-4" data-testid="audit-panel">
            <div className="flex items-center gap-2">
              <span className="grid size-7 place-items-center rounded-md bg-accent text-accent-foreground">
                <CircleAlert className="size-3.5" aria-hidden="true" />
              </span>
              <h3 className="m-0 text-sm font-semibold text-foreground">
                {t("system.auditTitle")}
              </h3>
            </div>
            {audit.length === 0 ? (
              operationsLoading ? (
                <LoadingState
                  label={t("system.auditLoading")}
                  testId="system-audit-loading"
                />
              ) : operationsError ? null : (
                <EmptyState
                  title={t("system.auditEmpty")}
                  testId="system-audit-empty"
                  className="py-6"
                />
              )
            ) : (
              <ul
                className="m-0 grid list-none gap-2 p-0"
                data-testid="system-audit-list"
              >
                {audit.map((entry) => {
                  const label = auditActionLabel(t, entry.action);
                  const resource = auditResourceTitle(entry.details);
                  const changed = auditChangedFields(t, entry.details);
                  return (
                    <li
                      key={entry.id}
                      className="grid gap-1 rounded-lg border border-border bg-background/50 px-3 py-2"
                      data-testid={`system-audit-entry-${entry.id}`}
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <strong className="text-xs font-semibold text-foreground">
                          {label}
                        </strong>
                        {label !== entry.action ? (
                          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                            {entry.action}
                          </code>
                        ) : null}
                      </div>
                      {resource || changed ? (
                        <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                          {resource ? (
                            <span className="font-medium text-foreground">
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
                      <span className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px] text-muted-foreground">
                        <span>{entry.actor}</span>
                        <span aria-hidden="true">·</span>
                        <span>
                          {formatDate(entry.created_at, i18n.language)}
                        </span>
                        {entry.target_id ? (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="break-all">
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
        "grid content-start gap-2.5 border-l-4 p-4",
        STATUS_BORDER[status],
      )}
      data-testid={`service-${name}`}
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="m-0 text-sm font-semibold text-foreground">
          {t(`system.service.${name}`)}
        </h3>
        <Badge variant={STATUS_BADGE[status]}>
          {t(`system.status.${status}`)}
        </Badge>
      </div>
      <p className="m-0 text-xs leading-relaxed text-muted-foreground">
        {detail}
      </p>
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
        "grid content-start gap-2.5 border-l-4 p-4",
        passed ? "border-l-success" : "border-l-destructive",
      )}
      data-testid={`doctor-check-${check.key}`}
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="m-0 text-sm font-semibold text-foreground">{label}</h3>
        <Badge variant={passed ? "success" : "destructive"}>
          {passed ? t("system.check.pass") : t("system.check.fail")}
        </Badge>
      </div>
      <p className="m-0 text-xs leading-relaxed text-muted-foreground">
        {message}
      </p>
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
              <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px]">
                {check.code}
              </code>
            </dd>
          </>
        ) : null}
      </dl>
    </Card>
  );
}
