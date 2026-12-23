import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle } from "lucide-react";

import {
  ApiError,
  purgeSource,
  type PurgeCitingPage,
  type Source,
} from "../api";
import { translateApiError } from "../errors";
import { formatNumber } from "../format";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "./ui/alert-dialog";
import { Button } from "./ui/button";

function citingPagesFrom(details: Record<string, unknown>): PurgeCitingPage[] {
  const raw = details.citing_pages;
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.filter((item): item is PurgeCitingPage => {
    if (typeof item !== "object" || item === null) {
      return false;
    }
    const value = item as Record<string, unknown>;
    return (
      typeof value.id === "string" &&
      typeof value.title === "string" &&
      typeof value.path === "string"
    );
  });
}

export function PurgeSourceDialog({
  source,
  open,
  onOpenChange,
  onPurged,
}: {
  source: Source;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onPurged: () => void | Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [citingPages, setCitingPages] = useState<PurgeCitingPage[]>([]);

  useEffect(() => {
    if (open) {
      setError(null);
      setCitingPages([]);
    }
  }, [open, source.id]);

  async function confirmPurge() {
    if (pendingRef.current) {
      return;
    }
    pendingRef.current = true;
    setPending(true);
    setError(null);
    setCitingPages([]);
    try {
      await purgeSource(source.id);
      await onPurged();
      onOpenChange(false);
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "source.purge_blocked") {
        setCitingPages(citingPagesFrom(caught.details));
      } else {
        setError(translateApiError(caught, t, "sources.purgeFailed"));
      }
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!pending) {
          onOpenChange(next);
        }
      }}
    >
      <AlertDialogContent data-testid="purge-dialog">
        <AlertDialogHeader>
          <AlertDialogTitle>
            {t("sources.purgeTitle", { title: source.title })}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {t("sources.purgeDescription")}
          </AlertDialogDescription>
        </AlertDialogHeader>

        <ul
          className="m-0 grid list-disc gap-1.5 pl-5 text-sm text-muted-foreground"
          data-testid="purge-dialog-consequences"
        >
          <li>
            {t("sources.purgeConsequencesVersions", {
              count: source.version,
              formatted: formatNumber(source.version, i18n.language),
              title: source.title,
            })}
          </li>
          <li>
            {t("sources.purgeConsequencesFile", {
              filename: source.filename,
            })}
          </li>
          <li>
            {source.page_count !== null
              ? t("sources.purgeConsequencesPages", {
                  count: source.page_count,
                  formatted: formatNumber(source.page_count, i18n.language),
                })
              : t("sources.purgeConsequencesPagesUnknown")}
          </li>
          <li>{t("sources.purgeConsequencesEmbeddings")}</li>
          <li>{t("sources.purgeConsequencesWiki")}</li>
        </ul>
        <p className="m-0 text-xs text-muted-foreground">
          {t("sources.purgePerItemNote")}
        </p>

        {citingPages.length > 0 ? (
          <div
            className="grid gap-2 rounded-lg border border-warning/50 bg-warning-soft/60 p-3 text-sm text-foreground"
            role="alert"
            data-testid="purge-dialog-conflict"
          >
            <p className="m-0 flex items-center gap-2 font-semibold">
              <AlertTriangle className="size-4 shrink-0 text-warning" aria-hidden="true" />
              {t("sources.purgeBlockedTitle")}
            </p>
            <p className="m-0 text-xs text-muted-foreground">
              {t("sources.purgeBlockedLead")}
            </p>
            <ul className="m-0 grid list-disc gap-1.5 pl-5">
              {citingPages.map((page) => (
                <li key={page.id} data-testid={`purge-conflict-${page.id}`}>
                  <span className="font-medium">{page.title}</span>
                  <span className="block text-xs text-muted-foreground">
                    {t("sources.purgeConflictRef", {
                      id: page.id,
                      path: page.path,
                    })}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {error ? (
          <p
            className="m-0 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive"
            role="alert"
            data-testid="purge-dialog-error"
          >
            {error}
          </p>
        ) : null}

        <AlertDialogFooter>
          <AlertDialogCancel
            data-testid="purge-dialog-cancel"
            disabled={pending}
          >
            {t("sources.purgeCancel")}
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            data-testid="purge-dialog-confirm"
            onClick={() => void confirmPurge()}
            disabled={pending}
            aria-busy={pending}
          >
            {pending
              ? t("sources.purging")
              : citingPages.length > 0
                ? t("sources.purgeRetry")
                : t("sources.purgeConfirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
