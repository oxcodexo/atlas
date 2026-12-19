import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { ShieldCheck } from "lucide-react";

import { useAuth } from "../auth";
import { LoadingScreen } from "../components/LoadingScreen";
import { ThemeMenu } from "../components/ThemeMenu";
import { Button } from "../components/ui/button";
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
} from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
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
    <main className="relative grid min-h-screen overflow-hidden bg-background text-foreground">
      <div
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_left,var(--accent),transparent_46%)] opacity-80"
        aria-hidden="true"
      />
      <div className="absolute right-4 top-4 z-10">
        <ThemeMenu />
      </div>
      <div className="relative z-0 flex min-h-screen items-center justify-center p-4 sm:p-8">
        <section
          className="w-full max-w-md"
          aria-labelledby="login-title"
        >
          <Card className="border-border/80 shadow-[var(--shadow-overlay)]">
            <CardHeader className="space-y-2 p-6 pb-4 sm:p-8 sm:pb-5">
              <div
                className="mb-2 grid size-12 place-items-center rounded-xl bg-primary text-lg font-extrabold text-primary-foreground shadow-sm"
                aria-hidden="true"
              >
                A
              </div>
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-primary">
                {t("login.eyebrow")}
              </p>
              <h1
                id="login-title"
                className="text-3xl font-bold tracking-tight text-foreground"
              >
                ATLAS
              </h1>
              <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">
                {t("login.lead")}
              </p>
            </CardHeader>
            <CardContent className="p-6 pt-2 sm:p-8 sm:pt-4">
              <form onSubmit={handleSubmit} className="grid gap-4">
                <div className="grid gap-2">
                  <Label htmlFor="login-username">
                    {t("login.username")}
                  </Label>
                  <Input
                    id="login-username"
                    name="username"
                    autoComplete="username"
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    required
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="login-password">
                    {t("login.password")}
                  </Label>
                  <Input
                    id="login-password"
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    required
                  />
                </div>
                {error ? (
                  <p
                    className="rounded-md border border-destructive/40 bg-destructive-soft px-3 py-2 text-sm text-destructive"
                    role="alert"
                  >
                    {error}
                  </p>
                ) : null}
                <Button type="submit" className="mt-1 w-full" disabled={submitting}>
                  {submitting ? t("login.submitting") : t("login.submit")}
                </Button>
              </form>
            </CardContent>
            <CardFooter className="items-start gap-2 border-t border-border/70 px-6 py-4 text-xs leading-relaxed text-muted-foreground sm:px-8">
              <ShieldCheck
                className="mt-0.5 size-4 shrink-0 text-primary"
                aria-hidden="true"
              />
              <p className="m-0">{t("login.hint")}</p>
            </CardFooter>
          </Card>
        </section>
      </div>
    </main>
  );
}
