import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useAuth } from "../auth";

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1"]);

/**
 * The Control UI uses the same host as the study app: direct loopback keeps
 * port 18789 over HTTP, while a Tailscale Serve HTTPS origin uses port 8443.
 * The Tailscale Serve deployment contract pins that second port.
 */
function controlUiUrl(): string {
  const { protocol, hostname } = window.location;
  return protocol === "https:"
    ? `https://${hostname}:8443`
    : `http://${hostname}:18789`;
}

export function DashboardPage() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const hostname = window.location.hostname.replace(/^\[(.*)\]$/, "$1");
  const showRouter = LOOPBACK_HOSTS.has(hostname);

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("dashboard.eyebrow")}</p>
          <h1>{t("dashboard.title")}</h1>
          <p className="muted">
            {t("dashboard.greeting", { username: user?.username ?? "" })}
          </p>
        </div>
        <Link className="button-link" to="/system">
          {t("dashboard.systemLink")}
        </Link>
      </header>

      <div className="grid two">
        <article className="panel">
          <h2>{t("dashboard.working")}</h2>
          <ul className="checklist">
            <li>{t("dashboard.working.database")}</li>
            <li>{t("dashboard.working.api")}</li>
            <li>{t("dashboard.working.auth")}</li>
            <li>{t("dashboard.working.ui")}</li>
            <li>{t("dashboard.working.system")}</li>
          </ul>
        </article>

        <article className="panel">
          <h2>{t("dashboard.surfaces")}</h2>
          <p>{t("dashboard.surfaces.body")}</p>
          <p className="sensitivity-note" data-testid="chat-cloud-warning">
            {t("sensitivity.chatWarning")}
          </p>
          <div className="link-stack">
            <a href={controlUiUrl()} target="_blank" rel="noreferrer">
              {t("dashboard.openControl")}
            </a>
            {showRouter ? (
              <a href="http://127.0.0.1:20128" target="_blank" rel="noreferrer">
                {t("dashboard.openRouter")}
              </a>
            ) : null}
          </div>
        </article>
      </div>

      <article className="panel note">
        <h2>{t("dashboard.next")}</h2>
        <p>{t("dashboard.next.body")}</p>
      </article>
    </section>
  );
}
