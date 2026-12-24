import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import Markdown from "react-markdown";
import { Link, useNavigate, useParams } from "react-router-dom";
import remarkGfm from "remark-gfm";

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
import { translateApiError, translateCode } from "../errors";
import { formatDate } from "../format";
import {
  WIKI_ORIGIN_CLASS,
  WIKI_STATUS_CLASS,
  originLabel,
  splitList,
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

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [pageBody, historyBody, evidenceBody] = await Promise.all([
        getWikiPage(pageId),
        getWikiHistory(pageId),
        getWikiEvidence(pageId),
      ]);
      setPage(pageBody.page);
      setHistory(historyBody.items);
      setEvidence(evidenceBody);
      setProposing(false);
      setTitle(pageBody.page.title);
      setBody(pageBody.page.body);
      setTags(pageBody.page.tags.join(", "));
      setConcepts(pageBody.page.concepts.join(", "));
      setError(null);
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

  async function handleSave(event: React.FormEvent<HTMLFormElement>) {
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

  async function handlePropose(event: React.FormEvent<HTMLFormElement>) {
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
    if (!window.confirm(t("wiki.page.revertConfirm", { commit: commit.slice(0, 8) }))) {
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
      <section className="page-section">
        <p className="muted">{t("wiki.page.loading")}</p>
      </section>
    );
  }

  if (!page) {
    return (
      <section className="page-section">
        <p className="form-error">{error ?? t("wiki.page.notFound")}</p>
        <Link to="/wiki">{t("wiki.page.back")}</Link>
      </section>
    );
  }

  const editable = page.editable;
  const evidenceItems = evidence?.items ?? [];

  return (
    <section className="page-section" data-testid="wiki-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">
            <Link to="/wiki">{t("wiki.title")}</Link> · {page.course.toUpperCase()}
          </p>
          <h1 data-testid="wiki-page-title">{page.title}</h1>
          <div className="badges">
            <span className="badge neutral">{typeLabel(t, page.type)}</span>
            <span
              className={`badge ${WIKI_ORIGIN_CLASS[page.origin]}`}
              data-testid="wiki-origin"
            >
              {originLabel(t, page.origin)}
            </span>
            <span
              className={`badge ${WIKI_STATUS_CLASS[page.status]}`}
              data-testid="wiki-status"
            >
              {statusLabel(t, page.status)}
            </span>
            {page.ai_generated ? (
              <span className="badge pending" data-testid="wiki-ai">
                {t("wiki.badge.ai")}
              </span>
            ) : null}
          </div>
          <p className="muted wiki-page-path">{page.path}</p>
        </div>
        <div className="wiki-actions">
          {editable ? (
            <button
              type="button"
              data-testid="wiki-edit"
              onClick={() => setEditing((value) => !value)}
            >
              {editing ? t("wiki.page.cancelEdit") : t("wiki.page.edit")}
            </button>
          ) : null}
          {page.status === "draft" ? (
            <button
              type="button"
              data-testid="wiki-approve"
              className="ghost"
              disabled={busy}
              onClick={() => void handleApprove()}
            >
              {t("wiki.page.approve")}
            </button>
          ) : null}
          {page.status === "approved" ? (
            <>
              <button
                type="button"
                className="ghost"
                data-testid="wiki-propose"
                disabled={busy}
                onClick={() => setProposing((value) => !value)}
              >
                {proposing
                  ? t("wiki.page.cancelProposal")
                  : t("wiki.page.propose")}
              </button>
              <button
                type="button"
                className="ghost"
                disabled={busy}
                onClick={() => void handleDeprecate()}
              >
                {t("wiki.page.deprecate")}
              </button>
            </>
          ) : null}
        </div>
      </header>

      {notice ? (
        <p className="notice" data-testid="wiki-notice">
          {notice}
        </p>
      ) : null}
      {error ? <p className="form-error">{error}</p> : null}

      {page.status === "approved" ? (
        <p className="muted" data-testid="wiki-readonly">
          {t("wiki.page.approvedLocked")}
        </p>
      ) : null}

      {(editing && editable) || proposing ? (
        <article className="panel">
          <form
            className="wiki-form"
            onSubmit={(event) => {
              if (proposing) {
                void handlePropose(event);
              } else {
                void handleSave(event);
              }
            }}
          >
            {proposing ? (
              <p className="muted">{t("wiki.page.proposeHint")}</p>
            ) : null}
            <label>
              {t("wiki.create.noteTitle")}
              <input
                data-testid="wiki-title-input"
                type="text"
                maxLength={300}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.body")}
              <textarea
                data-testid="wiki-body-input"
                rows={14}
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.tags")}
              <input
                type="text"
                value={tags}
                onChange={(event) => setTags(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.concepts")}
              <input
                type="text"
                value={concepts}
                onChange={(event) => setConcepts(event.target.value)}
              />
            </label>
            <button
              type="submit"
              data-testid={proposing ? "wiki-proposal-submit" : "wiki-save"}
              disabled={busy || !title.trim()}
            >
              {proposing
                ? busy
                  ? t("wiki.page.submittingProposal")
                  : t("wiki.page.submitProposal")
                : busy
                  ? t("wiki.page.saving")
                  : t("wiki.page.save")}
            </button>
          </form>
        </article>
      ) : (
        <article className="panel wiki-read">
          <div className="wiki-markdown">
            <Markdown
              remarkPlugins={[remarkGfm]}
              components={{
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
                    const resolved = page.links[target] ?? target;
                    return (
                      <Link to={`/wiki/${encodeURIComponent(resolved)}`}>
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
                  if (href.startsWith("http://") || href.startsWith("https://")) {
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
        </article>
      )}

      {evidenceItems.length > 0 ? (
        <article className="panel">
          <h2>{t("wiki.page.evidence")}</h2>
          {evidence && evidence.summary.uncited_pages.length > 0 ? (
            <p className="form-error">
              {t("wiki.evidence.uncited", {
                pages: evidence.summary.uncited_pages.join(", "),
              })}
            </p>
          ) : null}
          <ul className="wiki-evidence">
            {evidenceItems.map((item, index) => (
              <li key={`${item.source_id}-${item.page}-${index}`}>
                <div className="badges">
                  <span className="badge neutral">
                    {t("wiki.page.sourcePage", { page: item.page ?? "?" })}
                  </span>
                  {item.citation_anchor ? (
                    <Link to={item.citation_anchor}>
                      {t("wiki.page.openSource")}
                    </Link>
                  ) : (
                    <span className="badge down">
                      {t("wiki.evidence.broken")}
                    </span>
                  )}
                  {item.source ? (
                    <span className="muted">
                      {item.source.title} · v{item.source.version}
                    </span>
                  ) : null}
                </div>
                {item.issues.length > 0 ? (
                  <p className="muted">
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
                <blockquote>{item.quote}</blockquote>
              </li>
            ))}
          </ul>
        </article>
      ) : evidence?.summary.missing_evidence &&
        evidence.summary.requires_evidence ? (
        <article className="panel">
          <h2>{t("wiki.page.evidence")}</h2>
          <p className="form-error">{t("wiki.evidence.missing")}</p>
        </article>
      ) : null}

      <article className="panel" data-testid="wiki-history">
        <div className="panel-heading">
          <h2>{t("wiki.page.history")}</h2>
          <span className="muted">
            {t("wiki.page.reviewedBy", {
              reviewer: page.reviewed_by ?? t("wiki.page.notReviewed"),
            })}
            {page.reviewed_at
              ? ` · ${formatDate(page.reviewed_at, i18n.language)}`
              : ""}
          </span>
        </div>
        {history.length === 0 ? (
          <p className="muted">{t("wiki.page.noHistory")}</p>
        ) : (
          <ol className="wiki-history">
            {history.map((item) => (
              <li key={item.commit}>
                <div>
                  <strong>{item.subject}</strong>
                  <p className="muted">
                    {item.author} · {formatDate(item.created_at, i18n.language)} ·{" "}
                    <code>{item.short_commit}</code>
                  </p>
                </div>
                {page.editable ? (
                  <button
                    type="button"
                    className="ghost"
                    data-testid={`wiki-revert-${item.short_commit}`}
                    disabled={busy}
                    onClick={() => void handleRevert(item.commit)}
                  >
                    {t("wiki.page.revert")}
                  </button>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </article>

      {writeLint ? (
        <article className="panel" data-testid="wiki-write-lint">
          <h2>{t("wiki.page.writeLint")}</h2>
          <p className="muted">
            {t("wiki.lint.summary", {
              errors: writeLint.counts.error,
              warnings: writeLint.counts.warning,
            })}
          </p>
          <ul className="wiki-findings">
            {writeLint.findings.map((finding, index) => (
              <li key={`${finding.code}-${index}`} className={`finding ${finding.severity}`}>
                <strong>{translateLintCode(t, finding.code)}</strong>
                <span className="muted"> — {finding.message}</span>
              </li>
            ))}
          </ul>
        </article>
      ) : null}
    </section>
  );
}
