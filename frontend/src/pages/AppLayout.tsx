import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";

export function AppLayout() {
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
            <span className="brand-subtitle">Étude locale</span>
          </div>
        </div>
        <nav aria-label="Navigation principale">
          <NavLink to="/" end>
            Tableau de bord
          </NavLink>
          <NavLink to="/sources">Sources</NavLink>
          <NavLink to="/system">Système</NavLink>
        </nav>
        <div className="account">
          <span>{user?.username}</span>
          <button type="button" className="ghost" onClick={handleLogout}>
            Se déconnecter
          </button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
      <footer className="footer">
        <span>ATLAS · Phase 0</span>
        <span>localhost uniquement</span>
      </footer>
    </div>
  );
}
