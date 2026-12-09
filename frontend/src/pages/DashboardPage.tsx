import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import { useAuth } from "../auth";

export function DashboardPage() {
  const { t } = useTranslation();
  const { user } = useAuth();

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
            <a href="http://127.0.0.1:18789" target="_blank" rel="noreferrer">
              {t("dashboard.openControl")}
            </a>
            <a href="http://127.0.0.1:20128" target="_blank" rel="noreferrer">
              {t("dashboard.openRouter")}
            </a>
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
