import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import Markdown from "react-markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import remarkGfm from "remark-gfm";
import {
  ArrowLeft,
  CheckCircle2,
  FileText,
  History,
  Pencil,
  Trash2,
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
import { Badge } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input, Textarea } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { translateApiError, translateCode } from "../errors";
import { formatDate } from "../format";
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
  "inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";

const markdownClass = [
  "wiki-markdown min-w-0 max-w-full text-sm leading-[1.65] text-foreground [overflow-wrap:anywhere]",
  "[&>:first-child]:mt-0 [&>:last-child]:mb-0",
  "[&_h1]:mt-6 [&_h1]:mb-2 [&_h1]:text-[1.7rem] [&_h1]:font-bold [&_h1]:leading-tight",
  "[&_h2]:mt-6 [&_h2]:mb-2 [&_h2]:text-[1.25rem] [&_h2]:font-semibold",
  "[&_h3]:mt-5 [&_h3]:mb-2 [&_h3]:text-base [&_h3]:font-semibold",
  "[&_p]:mb-3 [&_ul]:mb-3 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:mb-3 [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-1",
  "[&_code]:rounded-md [&_code]:bg-muted [&_code]:px-1 [&_code]:py-0.5 [&_code]:text-[0.88em]",
  "[&_pre]:mb-3 [&_pre]:max-w-full [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:bg-muted/60 [&_pre]:p-3",
  "[&_pre_code]:whitespace-pre [&_pre_code]:bg-transparent [&_pre_code]:p-0",
  "[&_blockquote]:mb-3 [&_blockquote]:border-l-[3px] [&_blockquote]:border-primary [&_blockquote]:pl-4 [&_blockquote]:text-muted-foreground",
  "[&_table]:mb-0 [&_table]:w-full [&_table]:border-collapse [&_table]:[overflow-wrap:normal]",
  "[&_th]:border [&_th]:border-border [&_th]:px-2 [&_th]:py-1.5 [&_th]:text-left",
  "[&_td]:border [&_td]:border-border [&_td]:px-2 [&_td]:py-1.5 [&_td]:text-left",
  "[&_a]:text-primary [&_a]:underline-offset-4 hover:[&_a]:underline",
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
    if (
      !window.confirm(
        t("wiki.page.revertConfirm", { commit: commit.slice(0, 8) }),
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await revertWikiPage(page.id, commit);
      await applyWrite(result);
      setNotice(t("wiki.page.revertedNotice"));
    } catch (caught) {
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
        <section className="grid gap-4">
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
  const isEditing = (editing && editable) || proposing;

  return (
    <section
      className="grid min-w-0 grid-cols-1 gap-5 [&>*]:min-w-0 [overflow-wrap:anywhere]"
      data-testid="wiki-page"
    >
      <header className="flex min-w-0 flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-2">
          <p className="m-0 flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-[0.14em] text-primary">
            <Link to="/wiki" className={linkClass}>
              <ArrowLeft className="size-3.5" aria-hidden="true" />
              {t("wiki.title")}
            </Link>
            <span className="text-muted-foreground">/</span>
            <span className="text-muted-foreground">
              {courseDescription(t, page.course)}
            </span>
          </p>
          <h1
            className="m-0 break-words text-3xl font-bold tracking-tight text-foreground sm:text-4xl"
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
          <p className="m-0 text-xs text-muted-foreground">
            <code className="break-all font-mono">{page.path}</code>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 lg:justify-end">
          {editable ? (
            <Button
              type="button"
              variant={editing ? "outline" : "default"}
              size="sm"
              data-testid="wiki-edit"
              onClick={() => setEditing((value) => !value)}
            >
              {editing ? null : <Pencil aria-hidden="true" />}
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
                type="button"
                variant="outline"
                size="sm"
                data-testid="wiki-propose"
                disabled={busy}
                aria-busy={busy}
                onClick={() => setProposing((value) => !value)}
              >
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
        <p
          className="m-0 min-w-0 rounded-lg border border-primary/40 bg-accent px-3 py-2 text-sm font-medium text-accent-foreground"
          role="status"
          data-testid="wiki-notice"
        >
          {notice}
        </p>
      ) : null}
      {error ? <ErrorState message={error} testId="wiki-page-error" /> : null}

      {page.type === "source" ? (
        <div
          className="flex min-w-0 items-start gap-2 rounded-lg border border-border bg-muted/50 px-3 py-2 text-sm text-muted-foreground"
          data-testid="wiki-source-managed"
        >
          <FileText
            className="mt-0.5 size-4 shrink-0 text-primary"
            aria-hidden="true"
          />
          <p className="m-0">{t("wiki.page.sourceManaged")}</p>
        </div>
      ) : null}

      {page.status === "approved" ? (
        <p
          className="m-0 min-w-0 rounded-lg border border-border bg-muted/50 px-3 py-2 text-sm text-muted-foreground"
          data-testid="wiki-readonly"
        >
          {t("wiki.page.approvedLocked")}
        </p>
      ) : null}

      {isEditing ? (
        <Card className="min-w-0 p-5">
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
            {proposing ? (
              <p className="m-0 text-sm text-muted-foreground">
                {t("wiki.page.proposeHint")}
              </p>
            ) : null}
            <div className="grid grid-cols-1 gap-1.5">
              <Label htmlFor="wiki-title-input">
                {t("wiki.create.noteTitle")}
              </Label>
              <Input
                id="wiki-title-input"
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
                data-testid="wiki-body-input"
                rows={14}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="grid grid-cols-1 gap-1.5">
                <Label htmlFor="wiki-tags-input">{t("wiki.create.tags")}</Label>
                <Input
                  id="wiki-tags-input"
                  type="text"
                  value={tags}
                  onChange={(event) => setTags(event.target.value)}
                />
              </div>
              <div className="grid grid-cols-1 gap-1.5">
                <Label htmlFor="wiki-concepts-input">
                  {t("wiki.create.concepts")}
                </Label>
                <Input
                  id="wiki-concepts-input"
                  type="text"
                  value={concepts}
                  onChange={(event) => setConcepts(event.target.value)}
                />
              </div>
            </div>
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                type="submit"
                size="sm"
                data-testid={
                  proposing ? "wiki-proposal-submit" : "wiki-save"
                }
                disabled={busy || !title.trim()}
                aria-busy={busy}
              >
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
                      className="wiki-table-scroll mb-3 max-w-full overflow-x-auto"
                      data-testid="wiki-table-scroll"
                    >
                      <table>{children}</table>
                    </div>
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
        <Card className="grid min-w-0 grid-cols-1 gap-3 p-5">
          <div className="flex items-center gap-2">
            <h2 className="m-0 text-base font-semibold text-foreground">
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
                className="grid min-w-0 grid-cols-1 gap-2 rounded-lg border border-border bg-background/50 p-3"
              >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge variant="outline">
                    {t("wiki.page.sourcePage", { page: item.page ?? "?" })}
                  </Badge>
                  {item.citation_anchor ? (
                    <Link
                      to={item.citation_anchor}
                      className="font-medium text-primary underline-offset-4 hover:underline"
                      data-testid={`wiki-evidence-link-${index}`}
                    >
                      {t("wiki.page.openSource")}
                    </Link>
                  ) : (
                    <Badge variant="destructive">
                      {t("wiki.evidence.broken")}
                    </Badge>
                  )}
                  {item.source ? (
                    <span className="text-muted-foreground">
                      {item.source.title} · v{item.source.version}
                    </span>
                  ) : null}
                </div>
                {item.issues.length > 0 ? (
                  <p className="m-0 text-xs text-destructive">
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
                <blockquote className="m-0 border-l-2 border-primary pl-3 text-sm text-muted-foreground">
                  {item.quote}
                </blockquote>
              </li>
            ))}
          </ul>
        </Card>
      ) : evidence?.summary.missing_evidence &&
        evidence.summary.requires_evidence ? (
        <Card className="grid min-w-0 grid-cols-1 gap-2 p-5">
          <h2 className="m-0 text-base font-semibold text-foreground">
            {t("wiki.page.evidence")}
          </h2>
          <ErrorState message={t("wiki.evidence.missing")} />
        </Card>
      ) : null}

      <Card className="grid min-w-0 grid-cols-1 gap-3 p-5" data-testid="wiki-history">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="m-0 flex items-center gap-2 text-base font-semibold text-foreground">
            <History className="size-4 text-primary" aria-hidden="true" />
            {t("wiki.page.history")}
          </h2>
          <span className="text-xs text-muted-foreground">
            {t("wiki.page.reviewedBy", {
              reviewer: page.reviewed_by ?? t("wiki.page.notReviewed"),
            })}
            {page.reviewed_at
              ? ` · ${formatDate(page.reviewed_at, i18n.language)}`
              : ""}
          </span>
        </div>
        {history.length === 0 ? (
          <p className="m-0 text-sm text-muted-foreground">
            {t("wiki.page.noHistory")}
          </p>
        ) : (
          <ol className="m-0 grid list-none grid-cols-1 gap-2 p-0">
            {history.map((item) => (
              <li
                key={item.commit}
                className="flex min-w-0 flex-wrap items-start justify-between gap-3 rounded-lg border border-border bg-background/50 px-3 py-2"
              >
                <div className="min-w-0 space-y-1">
                  <p className="m-0 break-words text-sm font-medium text-foreground">
                    {item.subject}
                  </p>
                  <p className="m-0 text-xs text-muted-foreground">
                    {item.author} ·{" "}
                    {formatDate(item.created_at, i18n.language)} ·{" "}
                    <code className="rounded bg-muted px-1 py-0.5 font-mono text-[11px]">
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
                    onClick={() => void handleRevert(item.commit)}
                  >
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
          className="grid min-w-0 grid-cols-1 gap-2 p-5"
          data-testid="wiki-write-lint"
        >
          <h2 className="m-0 text-base font-semibold text-foreground">
            {t("wiki.page.writeLint")}
          </h2>
          <p className="m-0 text-sm text-muted-foreground">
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
                    ? "grid min-w-0 grid-cols-1 gap-1 rounded-md border-l-4 border-l-destructive bg-background/50 px-3 py-2"
                    : "grid min-w-0 grid-cols-1 gap-1 rounded-md border-l-4 border-l-warning bg-background/50 px-3 py-2"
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
                  <strong className="text-sm font-semibold text-foreground">
                    {translateLintCode(t, finding.code)}
                  </strong>
                </div>
                <span className="text-xs text-muted-foreground">
                  {finding.message}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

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
