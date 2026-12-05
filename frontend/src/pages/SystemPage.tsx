import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  getDoctor,
  getHealth,
  runDoctor,
  type DoctorCheck,
  type DoctorSnapshot,
  type HealthSnapshot,
  type ServiceHealth,
} from "../api";

const SERVICE_LABELS: Record<string, string> = {
  api: "API d'étude",
  database: "Base de données PostgreSQL",
  worker: "Worker",
  gateway: "Passerelle OpenClaw",
  router: "Routeur 9Router",
};

const SERVICE_ORDER = ["api", "database", "worker", "gateway", "router"];

const STATUS_LABELS: Record<string, string> = {
  ok: "Fonctionnel",
  degraded: "Dégradé",
  down: "Indisponible",
};

const DOCTOR_CHECK_LABELS: Record<string, string> = {
  chat: "Chat",
  tool_call: "Appel d'outil",
  json: "JSON strict",
  embedding: "Embeddings",
  dimension: "Dimension et modèle épinglés",
};

const dateFormatter = new Intl.DateTimeFormat("fr-FR", {
  dateStyle: "long",
  timeStyle: "medium",
});

export function SystemPage() {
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
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Impossible de lire l'état du système.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  const loadDoctor = useCallback(async () => {
    try {
      const snapshot = await getDoctor();
      setDoctor(snapshot);
      setDoctorError(null);
    } catch (caught) {
      setDoctorError(
        caught instanceof ApiError
          ? caught.message
          : "Impossible de lire le diagnostic des modèles.",
      );
    }
  }, []);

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
      setDoctorError(
        caught instanceof ApiError
          ? caught.message
          : "Le diagnostic des modèles n'a pas pu être exécuté.",
      );
    } finally {
      setRunningDoctor(false);
    }
  }

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Exploitation</p>
          <h1>Système</h1>
          <p className="muted">
            État des services locaux, vérifié automatiquement toutes les quinze
            secondes.
          </p>
        </div>
        <button type="button" className="ghost" onClick={() => void load()}>
          Vérifier maintenant
        </button>
      </header>

      {loading && health === null ? <p className="muted">Vérification…</p> : null}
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
              <strong>État global : {STATUS_LABELS[health.overall_status]}</strong>
            </div>
            <span data-testid="health-timestamp">
              Vérifié le{" "}
              {dateFormatter.format(new Date(health.checked_at))}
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
            <p className="eyebrow">Modèles</p>
            <h2>Diagnostic des modèles</h2>
            <p className="muted">
              Vérifie le chat, le tool calling, le JSON strict, les embeddings et
              la dimension auprès du 9Router configuré. Aucun autre routeur n'est
              essayé.
            </p>
          </div>
          <button
            type="button"
            className="primary"
            onClick={() => void handleRunDoctor()}
            disabled={runningDoctor}
          >
            {runningDoctor ? "Diagnostic en cours…" : "Lancer le diagnostic"}
          </button>
        </header>

        {doctorError ? (
          <p className="form-error" role="alert">
            {doctorError}
          </p>
        ) : null}

        {doctor === null ? (
          <p className="muted">Chargement du diagnostic…</p>
        ) : null}

        {doctor !== null && doctor.run === null ? (
          <article className="panel note">
            <p className="muted">
              Aucun diagnostic exécuté. Lancez-le après avoir configuré un
              fournisseur et une clé API dans 9Router, avant d'ingérer des
              documents.
            </p>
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
                  Dernier diagnostic :{" "}
                  {doctor.run.status === "passed" ? "réussi" : "échec"}
                </strong>
              </div>
              <span data-testid="doctor-run-timestamp">
                Exécuté le{" "}
                {dateFormatter.format(new Date(doctor.run.finished_at))}
              </span>
            </div>

            <div className="grid two">
              <article className="panel">
                <h2>Configuration épinglée</h2>
                {doctor.pinned ? (
                  <dl className="service-meta pinned-meta">
                    <dt>Modèle de chat</dt>
                    <dd>{doctor.pinned.chat_model}</dd>
                    <dt>Modèle d'embeddings</dt>
                    <dd>{doctor.pinned.embedding_model}</dd>
                    <dt>Dimension épinglée</dt>
                    <dd data-testid="pinned-dimension">
                      {doctor.pinned.embedding_dimension}
                    </dd>
                    <dt>Épinglée le</dt>
                    <dd>
                      {dateFormatter.format(
                        new Date(doctor.pinned.checked_at),
                      )}
                    </dd>
                  </dl>
                ) : (
                  <p className="muted">
                    Aucune configuration épinglée tant que le diagnostic n'a pas
                    réussi. Les modèles et la dimension précédents restent
                    utilisés.
                  </p>
                )}
              </article>

              <article className="panel">
                <h2>Résumé</h2>
                <p className="muted">
                  {
                    doctor.run.checks.filter((check) => check.status === "pass")
                      .length
                  }{" "}
                  / {doctor.run.checks.length} vérifications réussies.
                </p>
                {doctor.run.checks.some((check) => check.status === "fail") ? (
                  <p className="muted">
                    Corrigez les échecs ci-dessous puis relancez le diagnostic.
                    Aucun repli vers un autre modèle ou routeur n'est effectué.
                  </p>
                ) : (
                  <p className="muted">
                    Le chat, le tool calling, le JSON strict, les embeddings et
                    la dimension sont utilisables.
                  </p>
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
  const status = service?.status ?? "down";
  return (
    <article className={`panel service-card ${status}`} data-testid={`service-${name}`}>
      <div className="service-heading">
        <h2>{SERVICE_LABELS[name] ?? name}</h2>
        <span className={`badge ${status}`}>{STATUS_LABELS[status]}</span>
      </div>
      <p>{service?.detail ?? "Aucune donnée de santé."}</p>
      <dl className="service-meta">
        {service?.latency_ms !== undefined ? (
          <>
            <dt>Latence</dt>
            <dd>{service.latency_ms} ms</dd>
          </>
        ) : null}
        {service?.http_status !== undefined ? (
          <>
            <dt>HTTP</dt>
            <dd>{service.http_status}</dd>
          </>
        ) : null}
        {service?.migration !== undefined ? (
          <>
            <dt>Migration</dt>
            <dd>{service.migration ?? "inconnue"}</dd>
          </>
        ) : null}
        {service?.worker_id ? (
          <>
            <dt>Worker</dt>
            <dd>{service.worker_id}</dd>
          </>
        ) : null}
        {service?.last_seen_at ? (
          <>
            <dt>Dernier signal</dt>
            <dd>{dateFormatter.format(new Date(service.last_seen_at))}</dd>
          </>
        ) : null}
      </dl>
    </article>
  );
}

function DoctorCheckCard({ check }: { check: DoctorCheck }) {
  const statusClass = check.status === "pass" ? "pass" : "fail";
  return (
    <article
      className={`panel doctor-check ${statusClass}`}
      data-testid={`doctor-check-${check.key}`}
    >
      <div className="service-heading">
        <h3>{DOCTOR_CHECK_LABELS[check.key] ?? check.key}</h3>
        <span className={`badge ${statusClass}`}>
          {check.status === "pass" ? "Réussi" : "Échec"}
        </span>
      </div>
      <p>{check.message}</p>
      <dl className="service-meta">
        {check.model ? (
          <>
            <dt>Modèle</dt>
            <dd>{check.model}</dd>
          </>
        ) : null}
        <dt>Latence</dt>
        <dd>{check.latency_ms} ms</dd>
        {check.dimension !== null ? (
          <>
            <dt>Dimension</dt>
            <dd>{check.dimension}</dd>
          </>
        ) : null}
        {check.code ? (
          <>
            <dt>Code</dt>
            <dd>
              <code>{check.code}</code>
            </dd>
          </>
        ) : null}
      </dl>
    </article>
  );
}
