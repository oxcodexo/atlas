import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { RefreshCw, Trash2 } from "lucide-react";

import {
  deleteWikiPage,
  getWikiDeleteImpact,
  type WikiDeleteImpact,
  type WikiPage,
} from "../api";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { typeLabel } from "../wiki";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "./ui/alert-dialog";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { ErrorState, LoadingState } from "./ui/state";

const dialogLinkClass =
  "min-w-0 rounded-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-popover [overflow-wrap:anywhere]";

export function WikiDeleteDialog({
  page,
  open,
  onOpenChange,
  onDeleted,
}: {
  page: WikiPage;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDeleted: () => void | Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const [impact, setImpact] = useState<WikiDeleteImpact | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const pendingRef = useRef(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    setDeleteError(null);
    setImpact(null);
    getWikiDeleteImpact(page.id)
      .then((result) => {
        if (!cancelled) {
          setImpact(result);
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setLoadError(
            translateApiError(caught, t, "wiki.delete.impactFailed"),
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
  }, [open, page.id, reloadToken, t]);

  async function confirmDelete() {
    if (pendingRef.current || impact === null) {
      return;
    }
    pendingRef.current = true;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteWikiPage(page.id);
      await onDeleted();
      onOpenChange(false);
    } catch (caught) {
      setDeleteError(translateApiError(caught, t, "wiki.delete.failed"));
    } finally {
      pendingRef.current = false;
      setDeleting(false);
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!deleting) {
          onOpenChange(next);
        }
      }}
    >
      <AlertDialogContent
        data-testid="wiki-delete-dialog"
        className="max-w-xl grid-cols-1 [overflow-wrap:anywhere]"
      >
        <AlertDialogHeader className="min-w-0">
          <AlertDialogTitle className="break-words [overflow-wrap:anywhere]">
            {t("wiki.delete.title", { title: page.title })}
          </AlertDialogTitle>
          <AlertDialogDescription className="break-words [overflow-wrap:anywhere]">
            {t("wiki.delete.description")}
          </AlertDialogDescription>
        </AlertDialogHeader>

        <ul
          className="m-0 grid min-w-0 list-disc grid-cols-1 gap-1.5 rounded-lg border border-border/70 bg-muted/30 py-3 pl-8 pr-4 text-sm text-muted-foreground [overflow-wrap:anywhere]"
          data-testid="wiki-delete-consequences"
        >
          <li>{t("wiki.delete.consequencesPage")}</li>
          <li>{t("wiki.delete.consequencesIndex")}</li>
          <li>{t("wiki.delete.consequencesReviews")}</li>
          <li>{t("wiki.delete.consequencesLinks")}</li>
        </ul>

        {loading ? (
          <LoadingState
            label={t("wiki.delete.loadingImpact")}
            testId="wiki-delete-impact-loading"
          />
        ) : null}

        {loadError ? (
          <div className="grid min-w-0 grid-cols-1 gap-2">
            <ErrorState
              message={loadError}
              testId="wiki-delete-impact-error"
            />
            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                data-testid="wiki-delete-impact-retry"
                onClick={() => setReloadToken((value) => value + 1)}
              >
                <RefreshCw aria-hidden="true" />
                {t("wiki.delete.retryImpact")}
              </Button>
            </div>
          </div>
        ) : null}

        {impact ? (
          <div className="grid min-w-0 grid-cols-1 gap-4">
            <section
              className="grid min-w-0 grid-cols-1 gap-2"
              aria-labelledby="wiki-delete-incoming-heading"
            >
              <h3
                id="wiki-delete-incoming-heading"
                className="m-0 flex flex-wrap items-center gap-2 text-sm font-bold tracking-[-0.01em] text-foreground"
              >
                {t("wiki.delete.incomingTitle")}
                <Badge variant="outline">
                  {impact.incoming_links.length}
                </Badge>
              </h3>
              {impact.incoming_links.length === 0 ? (
                <p
                  className="m-0 text-xs leading-relaxed text-muted-foreground"
                  data-testid="wiki-delete-incoming-empty"
                >
                  {t("wiki.delete.incomingEmpty")}
                </p>
              ) : (
                <ul
                  className="m-0 grid min-w-0 list-none grid-cols-1 gap-2 p-0"
                  data-testid="wiki-delete-incoming-links"
                >
                  {impact.incoming_links.map((link) => (
                    <li
                      key={link.id}
                      data-testid={`wiki-delete-incoming-${link.id}`}
                      className="grid min-w-0 grid-cols-1 gap-1 rounded-lg border border-border bg-background/50 px-3.5 py-3 text-sm [overflow-wrap:anywhere]"
                    >
                      <Link
                        to={`/wiki/${encodeURIComponent(link.id)}`}
                        onClick={() => onOpenChange(false)}
                        className={dialogLinkClass}
                      >
                        {link.title}
                      </Link>
                      <span className="min-w-0 break-all text-xs text-muted-foreground">
                        {link.course.toUpperCase()} · {typeLabel(t, link.type)}{" "}
                        · {link.id} · {link.path}
                      </span>
                      <span className="min-w-0 break-all text-xs text-muted-foreground">
                        {t("wiki.delete.incomingTargets", {
                          targets: link.targets.join(", "),
                        })}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section
              className="grid min-w-0 grid-cols-1 gap-2"
              aria-labelledby="wiki-delete-pending-heading"
            >
              <h3
                id="wiki-delete-pending-heading"
                className="m-0 flex flex-wrap items-center gap-2 text-sm font-bold tracking-[-0.01em] text-foreground"
              >
                {t("wiki.delete.pendingTitle")}
                <Badge variant="outline">
                  {impact.pending_reviews.length}
                </Badge>
              </h3>
              {impact.pending_reviews.length === 0 ? (
                <p
                  className="m-0 text-xs leading-relaxed text-muted-foreground"
                  data-testid="wiki-delete-pending-empty"
                >
                  {t("wiki.delete.pendingEmpty")}
                </p>
              ) : (
                <ul
                  className="m-0 grid min-w-0 list-none grid-cols-1 gap-2 p-0"
                  data-testid="wiki-delete-pending-reviews"
                >
                  {impact.pending_reviews.map((item) => (
                    <li
                      key={item.id}
                      data-testid={`wiki-delete-pending-${item.id}`}
                      className="grid min-w-0 grid-cols-1 gap-1.5 rounded-lg border border-border bg-background/50 px-3.5 py-3 text-sm [overflow-wrap:anywhere]"
                    >
                      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <span className="min-w-0 break-words font-semibold text-foreground">
                          {item.title}
                        </span>
                        <Badge variant="warning">
                          {t(`review.status.${item.status}`)}
                        </Badge>
                        <Badge
                          variant={
                            item.tier === "exam-critical"
                              ? "destructive"
                              : "muted"
                          }
                        >
                          {t(`review.tier.${item.tier}`)}
                        </Badge>
                      </div>
                      {item.reason ? (
                        <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground">
                          {item.reason}
                        </p>
                      ) : null}
                      <p className="m-0 break-all text-xs text-muted-foreground">
                        {t("wiki.delete.pendingRequestedBy", {
                          requester: item.requester,
                        })}
                        {item.created_at
                          ? ` · ${formatDate(item.created_at, i18n.language)}`
                          : ""}
                        {" · "}
                        {item.id}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        ) : null}

        {deleteError ? (
          <ErrorState message={deleteError} testId="wiki-delete-error" />
        ) : null}

        <AlertDialogFooter>
          <AlertDialogCancel
            data-testid="wiki-delete-cancel"
            disabled={deleting}
          >
            {t("common.cancel")}
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            data-testid="wiki-delete-confirm"
            onClick={() => void confirmDelete()}
            disabled={deleting || loading || impact === null}
            aria-busy={deleting}
          >
            <Trash2 aria-hidden="true" />
            {deleting
              ? t("wiki.delete.deleting")
              : deleteError
                ? t("wiki.delete.retry")
                : t("wiki.delete.confirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
