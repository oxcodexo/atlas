import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import Markdown from "react-markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import remarkGfm from "remark-gfm";
import {
  Archive,
  ArrowLeft,
  ArrowUpRight,
  CheckCircle2,
  ClipboardList,
  FileText,
  History,
  Lock,
  MessageSquarePlus,
  Pencil,
  Quote,
  RotateCcw,
  Save,
  Send,
  Trash2,
  X,
} from "lucide-react";

import {
  approveWikiPage,
  deprecateWikiPage,
  getWikiEvidence,
  getWikiHistory,
  getWikiPage,
  revertWikiPage,
  submitReviewItem,
  updateWikiPage,
  type WikiEvidenceReport,
  type WikiHistoryItem,
  type WikiPage,
  type WikiWriteResponse,
} from "../api";
import { WikiDeleteDialog } from "../components/WikiDeleteDialog";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "../components/ui/alert-dialog";
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Textarea } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Notice } from "../components/ui/notice";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { translateApiError, translateCode } from "../errors";
import { formatDate } from "../format";
import {
  eyebrowClass,
  hintClass,
  mutedClass,
  sectionTitleClass,
} from "../lib/styles";
import { cn } from "../lib/utils";
import { courseDescription } from "../sources";
import {
  isDeletableWikiPageType,
  originBadgeVariant,
  originLabel,
  splitList,
  statusBadgeVariant,
  statusLabel,
  translateLintCode,
  typeLabel,
} from "../wiki";

function markdownWithWikiLinks(body: string): string {
  return body.replace(
    /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]/g,
    (_match, target: string, label?: string) =>
      `[${(label ?? target).trim()}](/wiki/${encodeURIComponent(target.trim())})`,
  );
}

function DeletedWikiLink() {
  const { t } = useTranslation();
  return (
    <span
      data-testid="wiki-deleted-link"
      className="font-medium italic text-muted-foreground"
    >
      {t("wiki.page.deletedLink")}
    </span>
  );
}

const linkClass =
  "inline-flex items-center gap-1 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

const focusRingClass =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

const markdownClass = [
  "wiki-markdown min-w-0 max-w-full text-sm leading-[1.7] text-foreground [overflow-wrap:anywhere]",
  "[&>:first-child]:mt-0 [&>:last-child]:mb-0",
  "[&_h1]:mt-6 [&_h1]:mb-2 [&_h1]:text-[1.7rem] [&_h1]:font-bold [&_h1]:tracking-[-0.025em] [&_h1]:leading-tight",
  "[&_h2]:mt-6 [&_h2]:mb-2 [&_h2]:text-[1.25rem] [&_h2]:font-bold [&_h2]:tracking-[-0.02em]",
  "[&_h3]:mt-5 [&_h3]:mb-2 [&_h3]:text-base [&_h3]:font-semibold [&_h3]:tracking-[-0.01em]",
  "[&_p]:mb-3 [&_ul]:mb-3 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:mb-3 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-1",
  "[&_code]:rounded-md [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_code]:text-[0.88em]",
  "[&_pre]:mb-3 [&_pre]:max-w-full [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:border [&_pre]:border-border/70 [&_pre]:bg-muted/50 [&_pre]:p-3 [&_pre]:text-[13px] [&_pre]:leading-relaxed",
  "[&_pre]:focus-visible:outline-none [&_pre]:focus-visible:ring-2 [&_pre]:focus-visible:ring-ring [&_pre]:focus-visible:ring-offset-2 [&_pre]:focus-visible:ring-offset-card",
  "[&_pre_code]:whitespace-pre [&_pre_code]:bg-transparent [&_pre_code]:p-0",
  "[&_blockquote]:mb-3 [&_blockquote]:rounded-r-md [&_blockquote]:border-l-[3px] [&_blockquote]:border-primary [&_blockquote]:bg-muted/30 [&_blockquote]:py-1.5 [&_blockquote]:pl-4 [&_blockquote]:pr-3 [&_blockquote]:text-muted-foreground",
  "[&_table]:mb-0 [&_table]:w-full [&_table]:border-collapse [&_table]:text-sm [&_table]:[overflow-wrap:normal]",
  "[&_th]:border [&_th]:border-border [&_th]:bg-muted/60 [&_th]:px-2 [&_th]:py-1.5 [&_th]:text-left [&_th]:font-semibold [&_th]:text-foreground",
  "[&_td]:border [&_td]:border-border [&_td]:px-2 [&_td]:py-1.5 [&_td]:text-left [&_td]:align-top",
  "[&_img]:max-w-full [&_img]:rounded-md",
  "[&_a]:rounded-sm [&_a]:text-primary [&_a]:underline-offset-4 hover:[&_a]:underline [&_a]:focus-visible:outline-none [&_a]:focus-visible:ring-2 [&_a]:focus-visible:ring-ring [&_a]:focus-visible:ring-offset-2 [&_a]:focus-visible:ring-offset-card",
].join(" ");

export function WikiPageView() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { pageId = "" } = useParams();
  const [page, setPage] = useState<WikiPage | null>(null);
  const [history, setHistory] = useState<WikiHistoryItem[]>([]);
  const [evidence, setEvidence] = useState<WikiEvidenceReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [proposing, setProposing] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [tags, setTags] = useState("");
  const [concepts, setConcepts] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [writeLint, setWriteLint] = useState<WikiWriteResponse["lint"] | null>(
    null,
  );
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [revertCommit, setRevertCommit] = useState<string | null>(null);
  const [focusTarget, setFocusTarget] = useState<
    "edit" | "propose" | null
  >(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);
  const editButtonRef = useRef<HTMLButtonElement | null>(null);
  const proposeButtonRef = useRef<HTMLButtonElement | null>(null);
  const formOpen = (editing && Boolean(page?.editable)) || proposing;

  useEffect(() => {
    if (formOpen) {
      titleInputRef.current?.focus();
    }
  }, [formOpen]);

  useEffect(() => {
    if (!focusTarget || busy) {
      return;
    }
    const target =
      focusTarget === "propose"
        ? proposeButtonRef.current
        : editButtonRef.current;
    target?.focus();
    setFocusTarget(null);
  }, [busy, focusTarget]);

  const load = useCallback(async () => {
    setLoading(true);
    setPage(null);
    setHistory([]);
    setEvidence(null);
    setError(null);
    setNotice(null);
    setEditing(false);
    setProposing(false);
    setWriteLint(null);
    setDeleteOpen(false);
    setRevertCommit(null);
    setFocusTarget(null);
    try {
      const [pageBody, historyBody, evidenceBody] = await Promise.all([
        getWikiPage(pageId),
        getWikiHistory(pageId),
        getWikiEvidence(pageId),
      ]);
      setPage(pageBody.page);
      setHistory(historyBody.items);
      setEvidence(evidenceBody);
      setTitle(pageBody.page.title);
      setBody(pageBody.page.body);
      setTags(pageBody.page.tags.join(", "));
      setConcepts(pageBody.page.concepts.join(", "));
      if (pageBody.page.id !== pageId) {
        navigate(`/wiki/${encodeURIComponent(pageBody.page.id)}`, {
          replace: true,
        });
      }
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.page.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [navigate, pageId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  async function applyWrite(result: WikiWriteResponse) {
    setPage(result.page);
    setTitle(result.page.title);
    setBody(result.page.body);
    setTags(result.page.tags.join(", "));
    setConcepts(result.page.concepts.join(", "));
    setWriteLint(result.lint);
    setEditing(false);
    const [historyBody, evidenceBody] = await Promise.all([
      getWikiHistory(result.page.id),
      getWikiEvidence(result.page.id),
    ]);
    setHistory(historyBody.items);
    setEvidence(evidenceBody);
  }

  function closeForm() {
    const target =
      proposing && !(editing && page?.editable)
        ? (proposeButtonRef.current ?? editButtonRef.current)
        : (editButtonRef.current ?? proposeButtonRef.current);
    setEditing(false);
    setProposing(false);
    target?.focus();
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!page) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await updateWikiPage(page.id, {
        title: title.trim(),
        body,
        tags: splitList(tags),
        concepts: splitList(concepts),
      });
      await applyWrite(result);
      setNotice(t("wiki.page.saved"));
      setFocusTarget("edit");
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.page.saveFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handlePropose(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!page) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await submitReviewItem({
        kind: "wiki_page",
        target_id: page.id,
        title: title.trim(),
        course: page.course,
        reason: t("wiki.page.proposalReason"),
        proposal: {
          title: title.trim(),
          body,
          tags: splitList(tags),
          concepts: splitList(concepts),
        },
      });
      setProposing(false);
      setNotice(t("wiki.page.proposedNotice"));
      setFocusTarget("propose");
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.page.proposeFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleApprove() {
    if (!page) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await approveWikiPage(page.id);
      await applyWrite(result);
      setNotice(t("wiki.page.approvedNotice"));
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.page.approveFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeprecate() {
    if (!page) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await deprecateWikiPage(page.id);
      await applyWrite(result);
      setNotice(t("wiki.page.deprecatedNotice"));
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.page.deprecateFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function handleRevert(commit: string) {
    if (!page) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await revertWikiPage(page.id, commit);
      await applyWrite(result);
      setNotice(t("wiki.page.revertedNotice"));
      setRevertCommit(null);
    } catch (caught) {
      setRevertCommit(null);
      setError(translateApiError(caught, t, "wiki.page.revertFailed"));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <LoadingState
        label={t("wiki.page.loading")}
        testId="wiki-page-loading"
      />
    );
  }

  if (!page) {
    if (error) {
      return (
        <section className="grid min-w-0 gap-4">
          <ErrorState message={error} testId="wiki-page-error" />
          <div>
            <Button asChild variant="outline" size="sm">
              <Link to="/wiki">
                <ArrowLeft aria-hidden="true" />
                {t("wiki.page.back")}
              </Link>
            </Button>
          </div>
        </section>
      );
    }
    return (
      <EmptyState
        title={t("wiki.page.notFound")}
        testId="wiki-page-not-found"
        action={
          <Button asChild variant="outline" size="sm">
            <Link to="/wiki">{t("wiki.page.back")}</Link>
          </Button>
        }
      />
    );
  }

  const editable = page.editable;
  const evidenceItems = evidence?.items ?? [];
  const deletable = isDeletableWikiPageType(page.type);
  const isEditing = formOpen;

  return (
    <section
      className="grid min-w-0 grid-cols-1 gap-5 [&>*]:min-w-0 [overflow-wrap:anywhere]"
      data-testid="wiki-page"
    >
      <header className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2.5">
          <p className={cn(eyebrowClass, "flex flex-wrap items-center gap-2")}>
            <Link to="/wiki" className={linkClass}>
              <ArrowLeft className="size-3.5" aria-hidden="true" />
              {t("wiki.title")}
            </Link>
            <span className="text-muted-foreground" aria-hidden="true">
              /
            </span>
            <span className="text-muted-foreground">
              {courseDescription(t, page.course)}
            </span>
          </p>
          <h1
            className="m-0 break-words text-3xl font-bold tracking-[-0.025em] text-foreground sm:text-4xl"
            data-testid="wiki-page-title"
          >
            {page.title}
          </h1>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="outline">{typeLabel(t, page.type)}</Badge>
            <Badge
              variant={originBadgeVariant(page.origin)}
              data-testid="wiki-origin"
            >
              {originLabel(t, page.origin)}
            </Badge>
            <Badge
              variant={statusBadgeVariant(page.status)}
              data-testid="wiki-status"
            >
              {statusLabel(t, page.status)}
            </Badge>
            {page.ai_generated ? (
              <Badge variant="warning" data-testid="wiki-ai">
                {t("wiki.badge.ai")}
              </Badge>
            ) : null}
          </div>
          <p className="m-0 min-w-0 text-xs text-muted-foreground">
            <code className="inline-block max-w-full break-all rounded-md border border-border/70 bg-muted/60 px-1.5 py-0.5 font-mono text-[11px] leading-relaxed text-muted-foreground">
              {page.path}
            </code>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 lg:justify-end lg:pt-1">
          {editable ? (
            <Button
              ref={editButtonRef}
              type="button"
              variant={editing ? "outline" : "default"}
              size="sm"
              data-testid="wiki-edit"
              onClick={() => setEditing((value) => !value)}
            >
              {editing ? (
                <X aria-hidden="true" />
              ) : (
                <Pencil aria-hidden="true" />
              )}
              {editing ? t("wiki.page.cancelEdit") : t("wiki.page.edit")}
            </Button>
          ) : null}
          {page.status === "draft" ? (
            <Button
              type="button"
              size="sm"
              data-testid="wiki-approve"
              disabled={busy}
              aria-busy={busy}
              onClick={() => void handleApprove()}
            >
              <CheckCircle2 aria-hidden="true" />
              {t("wiki.page.approve")}
            </Button>
          ) : null}
          {page.status === "approved" ? (
            <>
              <Button
                ref={proposeButtonRef}
                type="button"
                variant="outline"
                size="sm"
                data-testid="wiki-propose"
                disabled={busy}
                aria-busy={busy}
                aria-expanded={proposing}
                onClick={() => setProposing((value) => !value)}
              >
                {proposing ? (
                  <X aria-hidden="true" />
                ) : (
                  <MessageSquarePlus aria-hidden="true" />
                )}
                {proposing
                  ? t("wiki.page.cancelProposal")
                  : t("wiki.page.propose")}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                data-testid="wiki-deprecate"
                disabled={busy}
                aria-busy={busy}
                onClick={() => void handleDeprecate()}
              >
                <Archive aria-hidden="true" />
                {t("wiki.page.deprecate")}
              </Button>
            </>
          ) : null}
          {deletable ? (
            <Button
              type="button"
              variant="destructive"
              size="sm"
              data-testid="wiki-delete"
              disabled={busy || isEditing}
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 aria-hidden="true" />
              {t("wiki.page.delete")}
            </Button>
          ) : null}
        </div>
      </header>

      {notice ? (
        <Notice role="status" testId="wiki-notice">
          {notice}
        </Notice>
      ) : null}
      {error ? <ErrorState message={error} testId="wiki-page-error" /> : null}

      {page.type === "source" ? (
        <Notice variant="info" icon={FileText} testId="wiki-source-managed">
          {t("wiki.page.sourceManaged")}
        </Notice>
      ) : null}

      {page.status === "approved" ? (
        <Notice variant="info" icon={Lock} testId="wiki-readonly">
          {t("wiki.page.approvedLocked")}
        </Notice>
      ) : null}

      {isEditing ? (
        <Card
          role="region"
          aria-labelledby="wiki-form-heading"
          className="min-w-0 p-5 sm:p-6"
          onKeyDown={(event) => {
            if (event.key === "Escape" && !event.defaultPrevented && !busy) {
              event.preventDefault();
              closeForm();
            }
          }}
        >
          <form
            className="grid grid-cols-1 gap-4"
            onSubmit={(event) => {
              if (proposing) {
                void handlePropose(event);
              } else {
                void handleSave(event);
              }
            }}
          >
            <div className="grid grid-cols-1 gap-1.5">
              <h2 id="wiki-form-heading" className={sectionTitleClass}>
                {proposing ? t("wiki.page.propose") : t("wiki.page.edit")}
              </h2>
              {proposing ? (
                <p className={hintClass}>{t("wiki.page.proposeHint")}</p>
              ) : null}
            </div>
            <div className="grid grid-cols-1 gap-1.5">
              <Label htmlFor="wiki-title-input">
                {t("wiki.create.noteTitle")}
              </Label>
              <Input
                ref={titleInputRef}
                id="wiki-title-input"
                name="title"
                autoComplete="off"
                data-testid="wiki-title-input"
                type="text"
                maxLength={300}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </div>
            <div className="grid grid-cols-1 gap-1.5">
              <Label htmlFor="wiki-body-input">{t("wiki.create.body")}</Label>
              <Textarea
                id="wiki-body-input"
                name="body"
                autoComplete="off"
                data-testid="wiki-body-input"
                className="min-h-56 font-mono text-[13px] leading-relaxed"
                rows={14}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="grid min-w-0 grid-cols-1 gap-1.5">
                <Label htmlFor="wiki-tags-input">{t("wiki.create.tags")}</Label>
                <Input
                  id="wiki-tags-input"
                  name="tags"
                  autoComplete="off"
                  type="text"
                  value={tags}
                  onChange={(event) => setTags(event.target.value)}
                />
              </div>
              <div className="grid min-w-0 grid-cols-1 gap-1.5">
                <Label htmlFor="wiki-concepts-input">
                  {t("wiki.create.concepts")}
                </Label>
                <Input
                  id="wiki-concepts-input"
                  name="concepts"
                  autoComplete="off"
                  type="text"
                  value={concepts}
                  onChange={(event) => setConcepts(event.target.value)}
                />
              </div>
            </div>
            <div className="flex flex-wrap justify-end gap-2 border-t border-border pt-4">
              <Button
                type="button"
                variant="outline"
                size="sm"
                data-testid={
                  proposing ? "wiki-proposal-cancel" : "wiki-edit-cancel"
                }
                disabled={busy}
                onClick={closeForm}
              >
                {t("common.cancel")}
              </Button>
              <Button
                type="submit"
                size="sm"
                data-testid={
                  proposing ? "wiki-proposal-submit" : "wiki-save"
                }
                disabled={busy || !title.trim()}
                aria-busy={busy}
              >
                {proposing ? (
                  <Send aria-hidden="true" />
                ) : (
                  <Save aria-hidden="true" />
                )}
                {proposing
                  ? busy
                    ? t("wiki.page.submittingProposal")
                    : t("wiki.page.submitProposal")
                  : busy
                    ? t("wiki.page.saving")
                    : t("wiki.page.save")}
              </Button>
            </div>
          </form>
        </Card>
      ) : (
        <Card className="min-w-0 max-w-full p-5 sm:p-6">
          <div className={markdownClass}>
            <Markdown
              remarkPlugins={[remarkGfm]}
              components={{
                table({ children }) {
                  return (
                    <div
                      role="region"
                      aria-label={t("wiki.page.tableRegion")}
                      tabIndex={0}
                      className={cn(
                        "wiki-table-scroll mb-3 max-w-full overflow-x-auto rounded-lg border border-border/70 bg-background/40",
                        focusRingClass,
                        "focus-visible:ring-offset-card",
                      )}
                      data-testid="wiki-table-scroll"
                    >
                      <table>{children}</table>
                    </div>
                  );
                },
                pre({ children }) {
                  return (
                    <pre
                      role="region"
                      aria-label={t("wiki.page.codeRegion")}
                      tabIndex={0}
                    >
                      {children}
                    </pre>
                  );
                },
                a({ href, children }) {
                  if (!href) {
                    return <>{children}</>;
                  }
                  if (href.startsWith("/wiki/")) {
                    const rawTarget = href.slice("/wiki/".length);
                    let target = rawTarget;
                    try {
                      target = decodeURIComponent(rawTarget);
                    } catch {
                      target = rawTarget;
                    }
                    const resolved = page.links[target];
                    if (resolved) {
                      return (
                        <Link to={`/wiki/${encodeURIComponent(resolved)}`}>
                          {children}
                        </Link>
                      );
                    }
                    if (page.deleted_links.includes(target)) {
                      return <DeletedWikiLink />;
                    }
                    return (
                      <Link to={`/wiki/${encodeURIComponent(target)}`}>
                        {children}
                      </Link>
                    );
                  }
                  const targetId = page.links[href];
                  if (targetId) {
                    return (
                      <Link to={`/wiki/${encodeURIComponent(targetId)}`}>
                        {children}
                      </Link>
                    );
                  }
                  if (page.deleted_links.includes(href)) {
                    return <DeletedWikiLink />;
                  }
                  if (
                    href.startsWith("http://") ||
                    href.startsWith("https://")
                  ) {
                    return (
                      <a href={href} target="_blank" rel="noreferrer">
                        {children}
                      </a>
                    );
                  }
                  return <a href={href}>{children}</a>;
                },
              }}
            >
              {markdownWithWikiLinks(page.body)}
            </Markdown>
          </div>
        </Card>
      )}

      {evidenceItems.length > 0 ? (
        <Card
          role="region"
          aria-labelledby="wiki-evidence-heading"
          className="grid min-w-0 grid-cols-1 gap-3.5 p-5 sm:p-6"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground"
              aria-hidden="true"
            >
              <Quote className="size-4" />
            </span>
            <h2 id="wiki-evidence-heading" className={sectionTitleClass}>
              {t("wiki.page.evidence")}
            </h2>
            <Badge variant="outline">{evidenceItems.length}</Badge>
          </div>
          {evidence && evidence.summary.uncited_pages.length > 0 ? (
            <ErrorState
              message={t("wiki.evidence.uncited", {
                pages: evidence.summary.uncited_pages.join(", "),
              })}
              testId="wiki-evidence-uncited"
            />
          ) : null}
          <ul
            className="m-0 grid list-none grid-cols-1 gap-3 p-0"
            data-testid="wiki-evidence"
          >
            {evidenceItems.map((item, index) => (
              <li
                key={`${item.source_id}-${item.page}-${index}`}
                className="grid min-w-0 grid-cols-1 gap-2 rounded-lg border border-border bg-background/50 p-3.5"
              >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge variant="outline">
                    {t("wiki.page.sourcePage", { page: item.page ?? "?" })}
                  </Badge>
                  {item.citation_anchor ? (
                    <Link
                      to={item.citation_anchor}
                      className={cn(
                        "inline-flex items-center gap-1 rounded-sm text-xs font-semibold text-primary underline-offset-4 hover:underline",
                        focusRingClass,
                      )}
                      data-testid={`wiki-evidence-link-${index}`}
                    >
                      {t("wiki.page.openSource")}
                      <ArrowUpRight className="size-3.5" aria-hidden="true" />
                    </Link>
                  ) : (
                    <Badge variant="destructive">
                      {t("wiki.evidence.broken")}
                    </Badge>
                  )}
                  {item.source ? (
                    <span className="min-w-0 break-words text-muted-foreground">
                      {item.source.title} · v{item.source.version}
                    </span>
                  ) : null}
                </div>
                {item.issues.length > 0 ? (
                  <p className="m-0 break-words text-xs text-destructive">
                    {item.issues
                      .map((issue) =>
                        translateCode(
                          issue.code,
                          issue.details,
                          issue.message,
                          t,
                        ),
                      )
                      .join("; ")}
                  </p>
                ) : null}
                <blockquote className="m-0 min-w-0 break-words border-l-2 border-primary pl-3 text-sm leading-relaxed text-muted-foreground">
                  {item.quote}
                </blockquote>
              </li>
            ))}
          </ul>
        </Card>
      ) : evidence?.summary.missing_evidence &&
        evidence.summary.requires_evidence ? (
        <Card
          role="region"
          aria-labelledby="wiki-evidence-missing-heading"
          className="grid min-w-0 grid-cols-1 gap-2.5 p-5 sm:p-6"
        >
          <h2 id="wiki-evidence-missing-heading" className={sectionTitleClass}>
            {t("wiki.page.evidence")}
          </h2>
          <ErrorState message={t("wiki.evidence.missing")} />
        </Card>
      ) : null}

      <Card
        role="region"
        aria-labelledby="wiki-history-heading"
        className="grid min-w-0 grid-cols-1 gap-3.5 p-5 sm:p-6"
        data-testid="wiki-history"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <span
              className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground"
              aria-hidden="true"
            >
              <History className="size-4" />
            </span>
            <h2 id="wiki-history-heading" className={sectionTitleClass}>
              {t("wiki.page.history")}
            </h2>
          </div>
          <span className="min-w-0 break-words text-xs text-muted-foreground">
            {t("wiki.page.reviewedBy", {
              reviewer: page.reviewed_by ?? t("wiki.page.notReviewed"),
            })}
            {page.reviewed_at
              ? ` · ${formatDate(page.reviewed_at, i18n.language)}`
              : ""}
          </span>
        </div>
        {history.length === 0 ? (
          <p className={mutedClass}>{t("wiki.page.noHistory")}</p>
        ) : (
          <ol className="m-0 grid list-none grid-cols-1 gap-2 p-0">
            {history.map((item) => (
              <li
                key={item.commit}
                className="flex min-w-0 flex-wrap items-start justify-between gap-3 rounded-lg border border-border bg-background/50 px-3.5 py-3"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="m-0 break-words text-sm font-semibold text-foreground">
                    {item.subject}
                  </p>
                  <p className="m-0 break-words text-xs text-muted-foreground">
                    {item.author} ·{" "}
                    {formatDate(item.created_at, i18n.language)} ·{" "}
                    <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px]">
                      {item.short_commit}
                    </code>
                  </p>
                </div>
                {page.editable ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    data-testid={`wiki-revert-${item.short_commit}`}
                    disabled={busy}
                    onClick={() => setRevertCommit(item.commit)}
                  >
                    <RotateCcw aria-hidden="true" />
                    {t("wiki.page.revert")}
                  </Button>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </Card>

      {writeLint ? (
        <Card
          role="region"
          aria-labelledby="wiki-write-lint-heading"
          className="grid min-w-0 grid-cols-1 gap-3 p-5 sm:p-6"
          data-testid="wiki-write-lint"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span
              className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground"
              aria-hidden="true"
            >
              <ClipboardList className="size-4" />
            </span>
            <h2 id="wiki-write-lint-heading" className={sectionTitleClass}>
              {t("wiki.page.writeLint")}
            </h2>
          </div>
          <p className={mutedClass}>
            {t("wiki.lint.summary", {
              errors: writeLint.counts.error,
              warnings: writeLint.counts.warning,
            })}
          </p>
          <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0">
            {writeLint.findings.map((finding, index) => (
              <li
                key={`${finding.code}-${index}`}
                className={
                  finding.severity === "error"
                    ? "grid min-w-0 grid-cols-1 gap-1 rounded-lg border border-border border-l-4 border-l-destructive bg-background/50 px-3 py-2"
                    : "grid min-w-0 grid-cols-1 gap-1 rounded-lg border border-border border-l-4 border-l-warning bg-background/50 px-3 py-2"
                }
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge
                    variant={
                      finding.severity === "error" ? "destructive" : "warning"
                    }
                  >
                    {t(`wiki.lint.severity.${finding.severity}`)}
                  </Badge>
                  <strong className="break-words text-sm font-semibold text-foreground">
                    {translateLintCode(t, finding.code)}
                  </strong>
                </div>
                <span className="min-w-0 break-words text-xs text-muted-foreground">
                  {finding.message}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <AlertDialog
        open={revertCommit !== null}
        onOpenChange={(next) => {
          if (!next && busy) {
            return;
          }
          if (!next) {
            setRevertCommit(null);
          }
        }}
      >
        <AlertDialogContent
          data-testid="wiki-revert-dialog"
          className="grid-cols-1 [overflow-wrap:anywhere]"
        >
          <AlertDialogHeader>
            <AlertDialogTitle className="break-words [overflow-wrap:anywhere]">
              {t("wiki.page.revertConfirm", {
                commit: (revertCommit ?? "").slice(0, 8),
              })}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t("wiki.page.revertDescription")}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel
              data-testid="wiki-revert-cancel"
              disabled={busy}
            >
              {t("common.cancel")}
            </AlertDialogCancel>
            <Button
              type="button"
              data-testid="wiki-revert-confirm"
              disabled={busy}
              aria-busy={busy}
              onClick={() => {
                if (revertCommit) {
                  void handleRevert(revertCommit);
                }
              }}
            >
              <RotateCcw aria-hidden="true" />
              {busy ? t("wiki.page.reverting") : t("wiki.page.revert")}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {deletable ? (
        <WikiDeleteDialog
          page={page}
          open={deleteOpen}
          onOpenChange={setDeleteOpen}
          onDeleted={() => navigate("/wiki", { replace: true })}
        />
      ) : null}
    </section>
  );
}
