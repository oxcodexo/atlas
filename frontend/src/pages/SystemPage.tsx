import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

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
  type UsageSummary,
} from "../api";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { isLoopbackOrigin, studySessionUrl } from "../controlUi";
import { translateApiError, translateCode } from "../errors";
import { formatBytes, formatDate, formatNumber } from "../format";
import { hasTranslation } from "../i18n";

const SERVICE_ORDER = ["api", "database", "worker", "gateway", "router"];

const DOCTOR_CHECK_KEYS = ["chat", "tool_call", "json", "embedding", "dimension"];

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

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("system.eyebrow")}</p>
          <h1>{t("system.title")}</h1>
          <p className="muted">{t("system.lead")}</p>
        </div>
        <button type="button" className="ghost" onClick={() => void load()}>
          {t("system.checkNow")}
        </button>
      </header>

      <article className="panel quick-links" data-testid="system-quick-links">
        <div className="panel-heading">
          <h2>{t("system.quickLinks")}</h2>
        </div>
        <div className="link-stack">
          <a
            className="button-link"
            data-testid="system-open-atlas"
            href={studySessionUrl()}
            target="_blank"
            rel="noreferrer"
          >
            {t("system.openAtlas")}
          </a>
          <Link
            className="approvals-link"
            data-testid="system-approvals-link"
            to="/system/approvals"
          >
            <span>{t("system.approvalsLink")}</span>
            <span
              className="badge pending"
              data-testid="pending-approvals-badge"
            >
              {pendingCount === null
                ? "…"
                : formatNumber(pendingCount, i18n.language)}
            </span>
          </Link>
          {showRouter ? (
            <a
              data-testid="system-open-router"
              href="http://127.0.0.1:20128"
              target="_blank"
              rel="noreferrer"
            >
              {t("system.openRouter")}
            </a>
          ) : null}
        </div>
        {pendingError ? (
          <p className="form-error">{pendingError}</p>
        ) : null}
        <p className="sensitivity-note" data-testid="chat-cloud-warning">
          {t("sensitivity.chatWarning")}
        </p>
      </article>

      {loading && health === null ? (
        <p className="muted">{t("system.checking")}</p>
      ) : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {health ? (
        <>
          <div className={`overall-banner ${health.overall_status}`}>
            <div>
              <span className="status-dot" aria-hidden="true" />
              <strong>
                {t("system.overall", {
                  status: t(`system.status.${health.overall_status}`),
                })}
              </strong>
            </div>
            <span data-testid="health-timestamp">
              {t("system.checkedAt", {
                date: formatDate(health.checked_at, i18n.language),
              })}
            </span>
          </div>

          <div className="grid services">
            {[
              ...SERVICE_ORDER,
              ...(health.services.backup ? ["backup"] : []),
            ].map((key) => (
              <ServiceCard key={key} name={key} service={health.services[key]} />
            ))}
          </div>
        </>
      ) : null}

      <section className="doctor-section" data-testid="doctor-panel">
        <header className="page-heading">
          <div>
            <p className="eyebrow">{t("system.modelsEyebrow")}</p>
            <h2>{t("system.doctorTitle")}</h2>
            <p className="muted">{t("system.doctorLead")}</p>
          </div>
          <button
            type="button"
            className="primary"
            onClick={() => void handleRunDoctor()}
            disabled={runningDoctor}
          >
            {runningDoctor ? t("system.doctorRunning") : t("system.runDoctor")}
          </button>
        </header>

        {doctorError ? (
          <p className="form-error" role="alert">
            {doctorError}
          </p>
        ) : null}

        {doctor === null ? (
          <p className="muted">{t("system.doctorLoading")}</p>
        ) : null}

        {doctor !== null && doctor.run === null ? (
          <article className="panel note">
            <p className="muted">{t("system.doctorNone")}</p>
          </article>
        ) : null}

        {doctor?.run ? (
          <>
            <div
              className={`overall-banner ${
                doctor.run.status === "passed" ? "ok" : "down"
              }`}
            >
              <div>
                <span className="status-dot" aria-hidden="true" />
                <strong data-testid="doctor-run-status">
                  {t("system.lastDoctor", {
                    status:
                      doctor.run.status === "passed"
                        ? t("system.doctorPassed")
                        : t("system.doctorFailed"),
                  })}
                </strong>
              </div>
              <span data-testid="doctor-run-timestamp">
                {t("system.runAt", {
                  date: formatDate(doctor.run.finished_at, i18n.language),
                })}
              </span>
            </div>

            <div className="grid two">
              <article className="panel">
                <h2>{t("system.pinnedConfig")}</h2>
                {doctor.pinned ? (
                  <dl className="service-meta pinned-meta">
                    <dt>{t("system.chatModel")}</dt>
                    <dd>{doctor.pinned.chat_model}</dd>
                    <dt>{t("system.embeddingModel")}</dt>
                    <dd>{doctor.pinned.embedding_model}</dd>
                    <dt>{t("system.pinnedDimension")}</dt>
                    <dd data-testid="pinned-dimension">
                      {formatNumber(
                        doctor.pinned.embedding_dimension,
                        i18n.language,
                      )}
                    </dd>
                    <dt>{t("system.pinnedAt")}</dt>
                    <dd>
                      {formatDate(doctor.pinned.checked_at, i18n.language)}
                    </dd>
                  </dl>
                ) : (
                  <p className="muted">{t("system.noPinned")}</p>
                )}
              </article>

              <article className="panel">
                <h2>{t("system.summary")}</h2>
                <p className="muted">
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
                {doctor.run.checks.some((check) => check.status === "fail") ? (
                  <p className="muted">{t("system.fixFailures")}</p>
                ) : (
                  <p className="muted">{t("system.allUsable")}</p>
                )}
              </article>
            </div>

            <div className="grid doctor-checks">
              {doctor.run.checks.map((check) => (
                <DoctorCheckCard key={check.key} check={check} />
              ))}
            </div>
          </>
        ) : null}
      </section>

      <section className="backup-section" data-testid="backups-panel">
        <header className="page-heading">
          <div>
            <p className="eyebrow">{t("system.recoveryEyebrow")}</p>
            <h2>{t("system.backupsTitle")}</h2>
            <p className="muted">{t("system.backupsLead")}</p>
          </div>
        </header>

        {operationsError ? (
          <p className="form-error" role="alert">
            {operationsError}
          </p>
        ) : null}

        {backups === null ? (
          <p className="muted">{t("system.backupsLoading")}</p>
        ) : null}

        {backups !== null && backups.latest === null ? (
          <article className="panel note">
            <p className="muted">{t("system.backupsNone")}</p>
          </article>
        ) : null}

        {backups?.latest ? (
          <>
            <div
              className={`overall-banner ${
                backups.latest.status === "succeeded"
                  ? "ok"
                  : backups.latest.status === "failed"
                    ? "down"
                    : "degraded"
              }`}
            >
              <div>
                <span className="status-dot" aria-hidden="true" />
                <strong data-testid="backup-status">
                  {t("system.lastBackup", {
                    status: t(`system.backupStatus.${backups.latest.status}`),
                  })}
                </strong>
              </div>
              <span data-testid="backup-timestamp">
                {formatDate(backups.latest.finished_at ?? backups.latest.created_at, i18n.language)}
              </span>
            </div>

            <div className="grid two">
              <article className="panel">
                <h3>{t("system.backupDetails")}</h3>
                <dl className="service-meta">
                  <dt>{t("system.backupSize")}</dt>
                  <dd data-testid="backup-size">
                    {backups.latest.size_bytes === null
                      ? t("system.unknown")
                      : formatBytes(backups.latest.size_bytes, i18n.language, t)}
                  </dd>
                  <dt>{t("system.backupTrigger")}</dt>
                  <dd>{backups.latest.trigger}</dd>
                  <dt>{t("system.backupRetention")}</dt>
                  <dd>
                    {t("system.retentionPolicy", {
                      daily: formatNumber(backups.retention.daily, i18n.language),
                      weekly: formatNumber(backups.retention.weekly, i18n.language),
                      monthly: formatNumber(backups.retention.monthly, i18n.language),
                    })}
                  </dd>
                  <dt>{t("system.backupConfigured")}</dt>
                  <dd>
                    {backups.configured
                      ? t("system.configuredYes")
                      : t("system.configuredNo")}
                  </dd>
                </dl>
                {backups.latest.error ? (
                  <p className="form-error">{backups.latest.error}</p>
                ) : null}
              </article>

              <article className="panel">
                <h3>{t("system.lastRestoreTest")}</h3>
                {backups.last_restore_test ? (
                  <>
                    <dl className="service-meta">
                      <dt>{t("system.restoreStatus")}</dt>
                      <dd data-testid="restore-test-status">
                        {t(
                          `system.restoreStatusValue.${backups.last_restore_test.status}`,
                        )}
                      </dd>
                      <dt>{t("system.restoreWhen")}</dt>
                      <dd>
                        {formatDate(
                          backups.last_restore_test.finished_at ??
                            backups.last_restore_test.created_at,
                          i18n.language,
                        )}
                      </dd>
                    </dl>
                    {backups.last_restore_test.error ? (
                      <p className="form-error">
                        {backups.last_restore_test.error}
                      </p>
                    ) : null}
                    {backups.last_successful_restore_test &&
                    backups.last_successful_restore_test.id !==
                      backups.last_restore_test.id ? (
                      <p className="muted" data-testid="last-successful-restore">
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
                  <p className="muted">{t("system.restoreTestNone")}</p>
                )}
              </article>
            </div>
          </>
        ) : null}

        <div className="grid two">
          <article className="panel">
            <h3>{t("system.usageTitle")}</h3>
            {usage ? (
              <dl className="service-meta">
                <dt>{t("system.usageCalls")}</dt>
                <dd>{formatNumber(usage.summary.calls, i18n.language)}</dd>
                <dt>{t("system.usageTokens")}</dt>
                <dd>{formatNumber(usage.summary.total_tokens, i18n.language)}</dd>
                <dt>{t("system.usageLatency")}</dt>
                <dd>
                  {formatNumber(usage.summary.average_latency_ms, i18n.language)} ms
                </dd>
                <dt>{t("system.usageCost")}</dt>
                <dd data-testid="usage-cost">
                  {usage.summary.estimated_cost_usd === null
                    ? t("system.costUnavailable")
                    : `$${usage.summary.estimated_cost_usd.toFixed(4)}`}
                </dd>
              </dl>
            ) : (
              <p className="muted">{t("system.usageLoading")}</p>
            )}
          </article>

          <article className="panel">
            <h3>{t("system.auditTitle")}</h3>
            {audit.length === 0 ? (
              <p className="muted">{t("system.auditEmpty")}</p>
            ) : (
              <ul className="plain-list">
                {audit.map((entry) => (
                  <li key={entry.id}>
                    <strong>{entry.action}</strong>{" "}
                    <span className="muted">{entry.actor}</span>
                    <br />
                    <span className="muted">
                      {formatDate(entry.created_at, i18n.language)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </article>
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
    <article
      className={`panel service-card ${status}`}
      data-testid={`service-${name}`}
    >
      <div className="service-heading">
        <h2>{t(`system.service.${name}`)}</h2>
        <span className={`badge ${status}`}>
          {t(`system.status.${status}`)}
        </span>
      </div>
      <p>{detail}</p>
      <dl className="service-meta">
        {service?.latency_ms !== undefined ? (
          <>
            <dt>{t("system.latency")}</dt>
            <dd>{formatNumber(service.latency_ms, i18n.language)} ms</dd>
          </>
        ) : null}
        {service?.http_status !== undefined ? (
          <>
            <dt>{t("system.http")}</dt>
            <dd>{formatNumber(service.http_status, i18n.language)}</dd>
          </>
        ) : null}
        {service?.migration !== undefined ? (
          <>
            <dt>{t("system.migration")}</dt>
            <dd>{service.migration ?? t("system.migrationUnknown")}</dd>
          </>
        ) : null}
        {service?.worker_id ? (
          <>
            <dt>{t("system.worker")}</dt>
            <dd>{service.worker_id}</dd>
          </>
        ) : null}
        {service?.last_seen_at ? (
          <>
            <dt>{t("system.lastSignal")}</dt>
            <dd>{formatDate(service.last_seen_at, i18n.language)}</dd>
          </>
        ) : null}
      </dl>
    </article>
  );
}

function DoctorCheckCard({ check }: { check: DoctorCheck }) {
  const { t, i18n } = useTranslation();
  const statusClass = check.status === "pass" ? "pass" : "fail";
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
    <article
      className={`panel doctor-check ${statusClass}`}
      data-testid={`doctor-check-${check.key}`}
    >
      <div className="service-heading">
        <h3>{label}</h3>
        <span className={`badge ${statusClass}`}>
          {check.status === "pass"
            ? t("system.check.pass")
            : t("system.check.fail")}
        </span>
      </div>
      <p>{message}</p>
      {check.technical_detail ? (
        <TechnicalDetails>{check.technical_detail}</TechnicalDetails>
      ) : null}
      <dl className="service-meta">
        {check.model ? (
          <>
            <dt>{t("system.model")}</dt>
            <dd>{check.model}</dd>
          </>
        ) : null}
        <dt>{t("system.latency")}</dt>
        <dd>{formatNumber(check.latency_ms, i18n.language)} ms</dd>
        {check.dimension !== null && check.dimension !== undefined ? (
          <>
            <dt>{t("system.dimension")}</dt>
            <dd>{formatNumber(check.dimension, i18n.language)}</dd>
          </>
        ) : null}
        {check.code ? (
          <>
            <dt>{t("system.code")}</dt>
            <dd>
              <code>{check.code}</code>
            </dd>
          </>
        ) : null}
      </dl>
    </article>
  );
}
