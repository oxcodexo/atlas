import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ChevronRight } from "lucide-react";

import {
  getFriendKeyConnections,
  revokeFriendKeyConnection,
  type FriendKeyConnection,
} from "../api";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { hintClass } from "../lib/styles";
import { Button } from "./ui/button";
import { ErrorState, LoadingState } from "./ui/state";

/** A key's live OAuth connections, each revocable on its own. */
export function FriendKeyConnections({ keyId }: { keyId: string }) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<FriendKeyConnection[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await getFriendKeyConnections(keyId));
    } catch (caught) {
      setError(
        translateApiError(caught, t, "settings.friendKeys.connections.failed"),
      );
    }
  }, [keyId, t]);

  useEffect(() => {
    if (open) {
      void load();
    }
  }, [open, load]);

  async function revoke(connectionId: string) {
    setPending(true);
    setError(null);
    try {
      await revokeFriendKeyConnection(keyId, connectionId);
      await load();
    } catch (caught) {
      setError(
        translateApiError(caught, t, "settings.friendKeys.connections.failed"),
      );
    } finally {
      setPending(false);
      setConfirming(null);
    }
  }

  const live = items?.filter(
    (item) => item.status === "active" || item.status === "no_courses",
  );

  return (
    <div className="grid min-w-0 gap-2 border-t border-border pt-3">
      <div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          data-testid="friend-key-connections-toggle"
          aria-expanded={open}
          onClick={() => setOpen((current) => !current)}
        >
          {open ? (
            <ChevronDown aria-hidden="true" />
          ) : (
            <ChevronRight aria-hidden="true" />
          )}
          {t("settings.friendKeys.connections.title")}
        </Button>
      </div>
      {open ? (
        <div
          className="grid min-w-0 gap-2"
          data-testid="friend-key-connections"
        >
          <p className={hintClass}>
            {t("settings.friendKeys.connections.hint")}
          </p>
          {error ? <ErrorState message={error} /> : null}
          {!live && !error ? (
            <LoadingState
              label={t("settings.friendKeys.connections.loading")}
            />
          ) : null}
          {live?.length === 0 ? (
            <p className={hintClass}>
              {t("settings.friendKeys.connections.empty")}
            </p>
          ) : null}
          {live?.map((item) => (
            <div
              key={item.id}
              data-testid="friend-key-connection"
              className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3 text-xs"
            >
              <div className="grid min-w-0 gap-1 [overflow-wrap:anywhere]">
                <span className="text-sm font-semibold text-foreground">
                  {item.client_name}
                </span>
                <code className="text-muted-foreground">{item.client_id}</code>
                <span className="text-muted-foreground">
                  {t("settings.friendKeys.courses")}:{" "}
                  {item.effective_course_scopes
                    .map((course) => course.toUpperCase())
                    .join(", ") || "—"}
                </span>
                <span className="text-muted-foreground">
                  {t("settings.friendKeys.createdLabel")}:{" "}
                  {formatDate(item.created_at, i18n.language)}
                  {" · "}
                  {t("settings.friendKeys.lastUsedLabel")}:{" "}
                  {item.last_used_at
                    ? formatDate(item.last_used_at, i18n.language)
                    : t("settings.friendKeys.neverUsed")}
                </span>
              </div>
              <Button
                type="button"
                variant={confirming === item.id ? "destructive" : "outline"}
                size="sm"
                data-testid="friend-key-connection-revoke"
                disabled={pending}
                onClick={() =>
                  confirming === item.id
                    ? void revoke(item.id)
                    : setConfirming(item.id)
                }
              >
                {confirming === item.id
                  ? t("settings.friendKeys.connections.confirm")
                  : t("settings.friendKeys.revoke")}
              </Button>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
