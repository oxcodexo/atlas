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
  CardHeader,
} from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { ErrorState } from "../components/ui/state";
import { translateApiError } from "../errors";
import { eyebrowClass } from "../lib/styles";
import { cn } from "../lib/utils";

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
    <main className="relative flex min-h-screen flex-col overflow-hidden bg-background text-foreground">
      <div
        className="pointer-events-none absolute inset-0"
        aria-hidden="true"
      >
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_left,var(--accent),transparent_44%)] opacity-90" />
        <div className="absolute inset-0 bg-[linear-gradient(to_right,var(--border)_1px,transparent_1px),linear-gradient(to_bottom,var(--border)_1px,transparent_1px)] bg-[size:32px_32px] opacity-40 [mask-image:radial-gradient(ellipse_at_center,black,transparent_72%)]" />
      </div>
      <div className="relative z-10 flex justify-end px-4 pt-4 sm:px-6 sm:pt-5">
        <ThemeMenu className="border border-border/80 bg-card/85 shadow-sm backdrop-blur hover:bg-accent" />
      </div>
      <div className="relative z-10 flex flex-1 items-center justify-center px-4 pb-8 pt-4 sm:px-6 sm:pb-10">
        <section className="w-full max-w-4xl" aria-labelledby="login-title">
          <Card className="overflow-hidden border-border/80 p-0 shadow-[var(--shadow-overlay)]">
            <div className="grid md:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
              <CardHeader className="relative m-0 flex flex-col justify-between gap-8 border-b border-sidebar-border bg-sidebar p-6 text-sidebar-foreground sm:p-8 md:border-b-0 md:border-r">
                <div className="space-y-3">
                  <div className="flex items-center gap-3">
                    <span
                      className="grid size-11 shrink-0 place-items-center rounded-lg bg-primary text-base font-extrabold text-primary-foreground shadow-sm ring-1 ring-inset ring-white/15"
                      aria-hidden="true"
                    >
                      A
                    </span>
                    <p
                      className={cn(
                        eyebrowClass,
                        "text-sidebar-muted-foreground",
                      )}
                    >
                      {t("login.eyebrow")}
                    </p>
                  </div>
                  <h1
                    id="login-title"
                    className="m-0 text-4xl font-black tracking-[-0.04em] text-sidebar-foreground sm:text-5xl"
                  >
                    ATLAS
                  </h1>
                  <p className="m-0 max-w-sm text-sm leading-relaxed text-sidebar-foreground/85">
                    {t("login.lead")}
                  </p>
                </div>
                <div className="flex items-start gap-2.5 border-t border-sidebar-border pt-4 text-xs leading-relaxed text-sidebar-muted-foreground">
                  <ShieldCheck
                    className="mt-0.5 size-4 shrink-0 text-sidebar-foreground/80"
                    aria-hidden="true"
                  />
                  <p className="m-0">{t("login.hint")}</p>
                </div>
              </CardHeader>
              <CardContent className="flex flex-col justify-center p-6 sm:p-8">
                <form onSubmit={handleSubmit} className="grid gap-4">
                  <div className="grid gap-2">
                    <Label htmlFor="login-username">
                      {t("login.username")}
                    </Label>
                    <Input
                      id="login-username"
                      name="username"
                      autoComplete="username"
                      autoCapitalize="none"
                      spellCheck={false}
                      value={username}
                      onChange={(event) => setUsername(event.target.value)}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? "login-error" : undefined}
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
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? "login-error" : undefined}
                      required
                    />
                  </div>
                  {error ? (
                    <ErrorState id="login-error" message={error} />
                  ) : null}
                  <Button
                    type="submit"
                    className="mt-1 h-11 w-full"
                    disabled={submitting}
                    aria-busy={submitting}
                  >
                    {submitting ? t("login.submitting") : t("login.submit")}
                  </Button>
                </form>
              </CardContent>
            </div>
          </Card>
        </section>
      </div>
    </main>
  );
}
