import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Check,
  CheckCircle2,
  Copy,
  KeyRound,
  RefreshCw,
  Trash2,
} from "lucide-react";

import {
  getInternalMcpToken,
  revokeInternalMcpToken,
  rotateInternalMcpToken,
  type InternalMcpToken,
  type InternalMcpTokenRotated,
  type InternalMcpTokenStatus,
} from "../api";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "./ui/alert-dialog";
import { Badge, type BadgeProps } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Notice } from "./ui/notice";
import { ErrorState, LoadingState } from "./ui/state";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { hintClass, sectionTitleClass } from "../lib/styles";
import { copyText } from "../lib/clipboard";

const STATUS_VARIANT: Record<
  InternalMcpTokenStatus,
  NonNullable<BadgeProps["variant"]>
> = {
  active: "success",
  revoked: "destructive",
  unconfigured: "warning",
};

function metadataFromRotated(rotated: InternalMcpTokenRotated): InternalMcpToken {
  return {
    scope: rotated.scope,
    configured: rotated.configured,
    status: rotated.status,
    scopes: rotated.scopes,
    env_var: rotated.env_var,
    secret_masked: rotated.secret_masked,
    created_at: rotated.created_at,
    rotated_at: rotated.rotated_at,
    revoked_at: rotated.revoked_at,
  };
}

function SecretPanel({
  rotated,
  onDismiss,
}: {
  rotated: InternalMcpTokenRotated;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState<"secret" | "env" | null>(null);
  const [copyFailed, setCopyFailed] = useState(false);
  const envLine = `${rotated.env_var}=${rotated.secret}`;

  async function handleCopy(kind: "secret" | "env", value: string) {
    setCopyFailed(false);
    const ok = await copyText(value);
    if (ok) {
      setCopied(kind);
    } else {
      setCopyFailed(true);
    }
  }

  return (
    <div
      className="grid min-w-0 gap-4 rounded-xl border border-primary/30 bg-accent/60 p-4"
      data-testid="internal-mcp-token-secret-panel"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground">
          <CheckCircle2 className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-1">
          <h3 className="m-0 text-base font-bold tracking-[-0.015em] text-foreground">
            {t("settings.internalMcpToken.secretTitle")}
          </h3>
          <p className={hintClass}>
            {t("settings.internalMcpToken.secretHint")}
          </p>
        </div>
      </div>
      <Notice variant="warning" role="status" testId="internal-mcp-token-secret-warning">
        {t("settings.internalMcpToken.secretWarning")}
      </Notice>
      <div className="grid min-w-0 gap-2">
        <Label htmlFor="internal-mcp-token-secret-value">
          {t("settings.internalMcpToken.secret")}
        </Label>
        <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
          <Input
            id="internal-mcp-token-secret-value"
            data-testid="internal-mcp-token-secret-value"
            readOnly
            value={rotated.secret}
            className="min-w-0 font-mono text-xs"
            onFocus={(event) => event.currentTarget.select()}
          />
          <Button
            type="button"
            variant="outline"
            data-testid="internal-mcp-token-copy-secret"
            onClick={() => void handleCopy("secret", rotated.secret)}
            className="shrink-0"
          >
            {copied === "secret" ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied === "secret"
              ? t("settings.internalMcpToken.copied")
              : t("settings.internalMcpToken.copySecret")}
          </Button>
        </div>
      </div>
      <div className="grid min-w-0 gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor="internal-mcp-token-env-block">
            {t("settings.internalMcpToken.envBlock")}
          </Label>
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="internal-mcp-token-copy-env"
            onClick={() => void handleCopy("env", envLine)}
          >
            {copied === "env" ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied === "env"
              ? t("settings.internalMcpToken.copied")
              : t("settings.internalMcpToken.copyEnv")}
          </Button>
        </div>
        <pre
          id="internal-mcp-token-env-block"
          data-testid="internal-mcp-token-env-block"
          className="m-0 max-h-56 min-w-0 overflow-auto whitespace-pre-wrap break-all rounded-lg border border-border bg-card p-3 font-mono text-xs leading-relaxed text-foreground"
        >
          {envLine}
        </pre>
      </div>
      {copyFailed ? (
        <ErrorState
          message={t("settings.internalMcpToken.copyFailed")}
          testId="internal-mcp-token-copy-error"
        />
      ) : null}
      <div>
        <Button
          type="button"
          variant="outline"
          data-testid="internal-mcp-token-secret-dismiss"
          onClick={onDismiss}
        >
          {t("settings.internalMcpToken.secretDismiss")}
        </Button>
      </div>
    </div>
  );
}

function RotateTokenDialog({
  onClose,
  onConfirm,
  pending,
  error,
}: {
  onClose: () => void;
  onConfirm: () => void;
  pending: boolean;
  error: string | null;
}) {
  const { t } = useTranslation();

  return (
    <AlertDialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) {
          onClose();
        }
      }}
    >
      <AlertDialogContent
        className="grid-cols-1"
        data-testid="internal-mcp-token-rotate-dialog"
      >
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t("settings.internalMcpToken.rotateTitle")}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t("settings.internalMcpToken.rotateDescription")}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ul className="m-0 grid min-w-0 list-disc gap-1.5 pl-5 text-sm text-muted-foreground [overflow-wrap:anywhere]">
          <li>{t("settings.internalMcpToken.rotateWarning")}</li>
        </ul>
        {error ? (
          <ErrorState message={error} testId="internal-mcp-token-rotate-error" />
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel
            data-testid="internal-mcp-token-rotate-cancel"
            disabled={pending}
          >
            {t("common.cancel")}
          </AlertDialogCancel>
          <Button
            type="button"
            data-testid="internal-mcp-token-rotate-confirm"
            onClick={onConfirm}
            disabled={pending}
            aria-busy={pending}
          >
            {pending
              ? t("settings.internalMcpToken.rotating")
              : t("settings.internalMcpToken.rotateConfirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function RevokeTokenDialog({
  onClose,
  onConfirm,
  pending,
  error,
}: {
  onClose: () => void;
  onConfirm: () => void;
  pending: boolean;
  error: string | null;
}) {
  const { t } = useTranslation();

  return (
    <AlertDialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) {
          onClose();
        }
      }}
    >
      <AlertDialogContent
        className="grid-cols-1"
        data-testid="internal-mcp-token-revoke-dialog"
      >
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t("settings.internalMcpToken.revokeTitle")}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t("settings.internalMcpToken.revokeDescription")}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ul className="m-0 grid min-w-0 list-disc gap-1.5 pl-5 text-sm text-muted-foreground [overflow-wrap:anywhere]">
          <li>{t("settings.internalMcpToken.revokeWarning")}</li>
        </ul>
        {error ? (
          <ErrorState message={error} testId="internal-mcp-token-revoke-error" />
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel
            data-testid="internal-mcp-token-revoke-cancel"
            disabled={pending}
          >
            {t("common.cancel")}
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            data-testid="internal-mcp-token-revoke-confirm"
            onClick={onConfirm}
            disabled={pending}
            aria-busy={pending}
          >
            {pending
              ? t("settings.internalMcpToken.revoking")
              : t("settings.internalMcpToken.revokeConfirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

export function InternalMcpTokenSection() {
  const { t, i18n } = useTranslation();
  const [token, setToken] = useState<InternalMcpToken | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [rotated, setRotated] = useState<InternalMcpTokenRotated | null>(null);
  const [dialog, setDialog] = useState<"rotate" | "revoke" | null>(null);
  const [pending, setPending] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    getInternalMcpToken()
      .then((body) => {
        if (!cancelled) {
          setToken(body);
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setLoadError(
            translateApiError(
              caught,
              t,
              "settings.internalMcpToken.loadFailed",
            ),
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
    // Load on mount and explicit retry; errors stay local to this section.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadTick]);

  async function handleRotate() {
    setPending(true);
    setActionError(null);
    try {
      const next = await rotateInternalMcpToken();
      setToken(metadataFromRotated(next));
      setRotated(next);
      setDialog(null);
    } catch (caught) {
      setActionError(
        translateApiError(caught, t, "settings.internalMcpToken.rotateFailed"),
      );
    } finally {
      setPending(false);
    }
  }

  async function handleRevoke() {
    setPending(true);
    setActionError(null);
    try {
      const next = await revokeInternalMcpToken();
      setToken(next);
      setRotated(null);
      setDialog(null);
    } catch (caught) {
      setActionError(
        translateApiError(caught, t, "settings.internalMcpToken.revokeFailed"),
      );
    } finally {
      setPending(false);
    }
  }

  function requestRotate() {
    setActionError(null);
    if (token?.status === "active") {
      setDialog("rotate");
    } else {
      void handleRotate();
    }
  }

  const status = token?.status ?? "unconfigured";

  return (
    <Card
      className="grid min-w-0 grid-cols-1 content-start gap-4 p-5"
      data-testid="settings-internal-mcp-token"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
          <KeyRound className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-1">
          <h2 className={sectionTitleClass}>
            {t("settings.internalMcpToken.title")}
          </h2>
          <p className={hintClass}>
            {t("settings.internalMcpToken.lead")}
          </p>
        </div>
      </div>

      {rotated ? (
        <SecretPanel rotated={rotated} onDismiss={() => setRotated(null)} />
      ) : null}

      {loading ? (
        <LoadingState
          label={t("settings.internalMcpToken.loading")}
          testId="internal-mcp-token-loading"
        />
      ) : null}
      {loadError ? (
        <div className="grid min-w-0 gap-2">
          <ErrorState
            message={loadError}
            testId="internal-mcp-token-load-error"
          />
          <div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="internal-mcp-token-retry"
              onClick={() => setReloadTick((tick) => tick + 1)}
            >
              {t("settings.internalMcpToken.retry")}
            </Button>
          </div>
        </div>
      ) : null}

      {!loading && !loadError && token ? (
        <div className="grid min-w-0 gap-4 rounded-lg border border-border bg-muted/20 p-4">
          <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
            <div className="grid min-w-0 gap-1">
              <span className="text-xs font-semibold text-muted-foreground">
                {t("settings.internalMcpToken.statusLabel")}
              </span>
              <Badge
                variant={STATUS_VARIANT[status]}
                data-testid="internal-mcp-token-status"
              >
                {t(`settings.internalMcpToken.status.${status}`)}
              </Badge>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                data-testid="internal-mcp-token-rotate"
                onClick={requestRotate}
                disabled={pending}
                aria-busy={pending}
              >
                <RefreshCw aria-hidden="true" />
                {status === "active"
                  ? t("settings.internalMcpToken.rotate")
                  : t("settings.internalMcpToken.generate")}
              </Button>
              {status === "active" ? (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  data-testid="internal-mcp-token-revoke"
                  onClick={() => {
                    setActionError(null);
                    setDialog("revoke");
                  }}
                  disabled={pending}
                >
                  <Trash2 aria-hidden="true" />
                  {t("settings.internalMcpToken.revoke")}
                </Button>
              ) : null}
            </div>
          </div>

          {token.configured && token.secret_masked ? (
            <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span>{t("settings.internalMcpToken.maskedSecret")}</span>
              <code
                className="break-all rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                data-testid="internal-mcp-token-masked"
              >
                {token.secret_masked}
              </code>
            </div>
          ) : null}

          <div className="grid min-w-0 gap-1.5">
            <span className="text-xs font-semibold text-muted-foreground">
              {t("settings.internalMcpToken.scopesLabel")}
            </span>
            <div className="flex min-w-0 flex-wrap gap-1.5">
              {token.scopes.map((scope) => (
                <Badge
                  key={scope}
                  variant="outline"
                  data-testid={`internal-mcp-token-scope-${scope}`}
                >
                  {scope.toUpperCase()}
                </Badge>
              ))}
            </div>
          </div>

          <dl className="m-0 grid min-w-0 grid-cols-1 gap-x-4 gap-y-2 border-t border-border pt-3 text-xs sm:grid-cols-3">
            <div className="grid min-w-0 gap-0.5">
              <dt className="text-muted-foreground">
                {t("settings.internalMcpToken.createdLabel")}
              </dt>
              <dd className="m-0 break-words font-semibold text-foreground">
                {token.created_at
                  ? formatDate(token.created_at, i18n.language)
                  : t("settings.internalMcpToken.never")}
              </dd>
            </div>
            <div className="grid min-w-0 gap-0.5">
              <dt className="text-muted-foreground">
                {t("settings.internalMcpToken.rotatedLabel")}
              </dt>
              <dd className="m-0 break-words font-semibold text-foreground">
                {token.rotated_at
                  ? formatDate(token.rotated_at, i18n.language)
                  : t("settings.internalMcpToken.never")}
              </dd>
            </div>
            <div className="grid min-w-0 gap-0.5">
              <dt className="text-muted-foreground">
                {t("settings.internalMcpToken.revokedLabel")}
              </dt>
              <dd className="m-0 break-words font-semibold text-foreground">
                {token.revoked_at
                  ? formatDate(token.revoked_at, i18n.language)
                  : t("settings.internalMcpToken.never")}
              </dd>
            </div>
          </dl>

          {actionError ? (
            <ErrorState
              message={actionError}
              testId="internal-mcp-token-action-error"
            />
          ) : null}

          <p className={hintClass}>
            {t("settings.internalMcpToken.cliHint")}
          </p>
          <code className="block break-all rounded-lg border border-border bg-card px-3 py-2 font-mono text-xs text-foreground">
            docker compose run --rm study atlas mcp-token-rotate
          </code>
        </div>
      ) : null}

      {dialog === "rotate" ? (
        <RotateTokenDialog
          onClose={() => setDialog(null)}
          onConfirm={() => void handleRotate()}
          pending={pending}
          error={actionError}
        />
      ) : null}
      {dialog === "revoke" ? (
        <RevokeTokenDialog
          onClose={() => setDialog(null)}
          onConfirm={() => void handleRevoke()}
          pending={pending}
          error={actionError}
        />
      ) : null}
    </Card>
  );
}
