import { useCallback, useEffect, useState } from "react";

import { ApiError, getHealth, type HealthSnapshot, type ServiceHealth } from "../api";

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

const dateFormatter = new Intl.DateTimeFormat("fr-FR", {
  dateStyle: "long",
  timeStyle: "medium",
});

export function SystemPage() {
  const [health, setHealth] = useState<HealthSnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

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

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      void load();
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [load]);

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
