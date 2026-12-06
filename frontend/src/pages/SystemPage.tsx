import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  getDoctor,
  getHealth,
  runDoctor,
  type DoctorCheck,
  type DoctorSnapshot,
  type HealthSnapshot,
  type ServiceHealth,
} from "../api";
import { TechnicalDetails } from "../components/TechnicalDetails";
import { translateApiError, translateCode } from "../errors";
import { formatDate, formatNumber } from "../format";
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

  useEffect(() => {
    void load();
    void loadDoctor();
    const timer = window.setInterval(() => {
      void load();
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [load, loadDoctor]);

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
            {SERVICE_ORDER.map((key) => (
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
