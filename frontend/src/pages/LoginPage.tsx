import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { LoadingScreen } from "../components/LoadingScreen";
import { translateApiError } from "../errors";

interface LoginLocationState {
  from?: string;
}

export function LoginPage() {
  const { t } = useTranslation();
  const { status, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("student");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (status === "loading") {
    return <LoadingScreen label={t("common.loadingSession")} />;
  }

  if (status === "authenticated" && !submitting) {
    return <Navigate to="/wiki" replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(username, password);
      const state = location.state as LoginLocationState | null;
      const destination =
        state?.from && state.from !== "/" ? state.from : "/wiki";
      navigate(destination, { replace: true });
    } catch (caught) {
      setError(translateApiError(caught, t, "login.failed"));
      setSubmitting(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="login-title">
        <div className="brand-mark" aria-hidden="true">
          A
        </div>
        <p className="eyebrow">{t("login.eyebrow")}</p>
        <h1 id="login-title">ATLAS</h1>
        <p className="muted">{t("login.lead")}</p>

        <form onSubmit={handleSubmit} className="stack">
          <label>
            {t("login.username")}
            <input
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
            />
          </label>
          <label>
            {t("login.password")}
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <button type="submit" className="primary" disabled={submitting}>
            {submitting ? t("login.submitting") : t("login.submit")}
          </button>
        </form>

        <p className="hint">{t("login.hint")}</p>
      </section>
    </main>
  );
}
