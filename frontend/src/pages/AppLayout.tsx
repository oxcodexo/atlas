import { useTranslation } from "react-i18next";
import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { studySessionUrl } from "../controlUi";

export function AppLayout() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark small" aria-hidden="true">
            A
          </span>
          <div>
            <strong>ATLAS</strong>
            <span className="brand-subtitle">{t("app.subtitle")}</span>
          </div>
        </div>
        <nav aria-label={t("nav.label")}>
          <NavLink to="/sources">{t("nav.sources")}</NavLink>
          <NavLink to="/wiki">{t("nav.wiki")}</NavLink>
          <NavLink to="/quizzes">{t("nav.quizzes")}</NavLink>
          <NavLink to="/progress">{t("nav.progress")}</NavLink>
          <NavLink to="/system">{t("nav.system")}</NavLink>
          <NavLink to="/settings">{t("nav.settings")}</NavLink>
        </nav>
        <a
          className="button-link open-atlas"
          data-testid="open-atlas"
          href={studySessionUrl()}
          target="_blank"
          rel="noreferrer"
        >
          {t("nav.openAtlas")}
        </a>
        <div className="account">
          <span>{user?.username}</span>
          <button type="button" className="ghost" onClick={handleLogout}>
            {t("nav.logout")}
          </button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
      <footer className="footer">
        <span>{t("app.phase")}</span>
        <span>{t("app.localOnly")}</span>
      </footer>
    </div>
  );
}
