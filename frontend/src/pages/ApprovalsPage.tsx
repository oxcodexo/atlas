import { useCallback, useEffect, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import {
  decideReviewItem,
  getReviewItem,
  listReviewItems,
  seedReviewItem,
  type ReviewDecision,
  type ReviewItem,
  type ReviewItemSummary,
  type ReviewKind,
  type ReviewStatus,
  type ReviewTier,
  type SourceCourse,
} from "../api";
import { translateApiError, translateCode } from "../errors";
import { formatDate } from "../format";
import {
  COURSE_CODES,
  courseDescription,
  kindLabel as sourceKindLabel,
} from "../sources";
import { statusLabel as wikiStatusLabel } from "../wiki";
import { ShortAnswerReview } from "../components/ShortAnswerReview";

type Filter<T extends string> = T | "all";

const TIERS: ReviewTier[] = ["normal", "exam-critical"];
const STATUSES: ReviewStatus[] = [
  "pending",
  "approved",
  "rejected",
  "changes_requested",
  "withdrawn",
];
const KINDS: ReviewKind[] = [
  "wiki_page",
  "quiz_item",
  "short_answer_grade",
  "exam_simulation",
];

const TIER_CLASS: Record<ReviewTier, string> = {
  normal: "neutral",
  "exam-critical": "fail",
};

const STATUS_CLASS: Record<ReviewStatus, string> = {
  pending: "pending",
  approved: "ok",
  rejected: "fail",
  changes_requested: "degraded",
  withdrawn: "degraded",
};

const KIND_LABEL: Record<ReviewKind, string> = {
  wiki_page: "review.kind.wiki_page",
  quiz_item: "review.kind.quiz_item",
  short_answer_grade: "review.kind.short_answer_grade",
  exam_simulation: "review.kind.exam_simulation",
};

const DECISION_NOTICE: Record<ReviewDecision, string> = {
  approved: "review.approvedNotice",
  rejected: "review.rejectedNotice",
  changes_requested: "review.changesRequestedNotice",
};

const DECISION_FAILED: Record<ReviewDecision, string> = {
  approved: "review.approveFailed",
  rejected: "review.rejectFailed",
  changes_requested: "review.requestChangesFailed",
};

function tierLabel(t: TFunction, tier: ReviewTier): string {
  return t(`review.tier.${tier}`);
}

function statusLabel(t: TFunction, status: ReviewStatus): string {
  return t(`review.status.${status}`);
}

function kindLabel(t: TFunction, kind: ReviewKind): string {
  return t(KIND_LABEL[kind]);
}

function auditLabel(t: TFunction, action: string): string {
  const key = `review.action.${action}`;
  const translated = t(key);
  return translated === key ? action : translated;
}

export function ApprovalsPage() {
  const { t, i18n } = useTranslation();
  const [kind, setKind] = useState<Filter<ReviewKind>>("all");
  const [tier, setTier] = useState<Filter<ReviewTier>>("all");
  const [status, setStatus] = useState<Filter<ReviewStatus>>("pending");
  const [course, setCourse] = useState<Filter<SourceCourse>>("all");
  const [items, setItems] = useState<ReviewItemSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busy, setBusy] = useState<ReviewDecision | "seed" | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await listReviewItems({ kind, tier, status, course });
      setItems(body.items);
      setSelectedId((current) => {
        if (current && body.items.some((item) => item.id === current)) {
          return current;
        }
        return body.items[0]?.id ?? null;
      });
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "review.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [course, kind, status, t, tier]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailLoading(true);
    getReviewItem(selectedId)
      .then((body) => {
        if (active) {
          setDetail(body.item);
          setReason("");
          setActionError(null);
        }
      })
      .catch((caught) => {
        if (active) {
          setActionError(translateApiError(caught, t, "review.detailFailed"));
        }
      })
      .finally(() => {
        if (active) {
          setDetailLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedId, t]);

  async function handleDecision(decision: ReviewDecision) {
    if (!detail) {
      return;
    }
    if (decision !== "approved" && !reason.trim()) {
      setActionError(t("review.reasonRequired"));
      return;
    }
    setBusy(decision);
    setActionError(null);
    setNotice(null);
    try {
      const body = await decideReviewItem(
        detail.id,
        decision,
        reason.trim() || undefined,
      );
      setDetail(body.item);
      setNotice(t(DECISION_NOTICE[decision]));
      setReason("");
      setReloadKey((value) => value + 1);
    } catch (caught) {
      setActionError(
        translateApiError(caught, t, DECISION_FAILED[decision]),
      );
    } finally {
      setBusy(null);
    }
  }

  async function handleSeed() {
    setBusy("seed");
    setActionError(null);
    setNotice(null);
    try {
      const body = await seedReviewItem();
      setKind("all");
      setTier("all");
      setStatus("pending");
      setCourse("all");
      setSelectedId(body.item.id);
      setDetail(body.item);
      setReason("");
      setNotice(t("review.seededNotice"));
      setReloadKey((value) => value + 1);
    } catch (caught) {
      setActionError(translateApiError(caught, t, "review.seedFailed"));
    } finally {
      setBusy(null);
    }
  }

  const approveBlocked =
    detail?.status === "pending" &&
    detail.evidence.required &&
    !detail.evidence.satisfied;

  return (
    <section className="page-section" data-testid="review-page">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("review.eyebrow")}</p>
          <h1>{t("review.title")}</h1>
          <p className="muted">{t("review.lead")}</p>
        </div>
        <div className="wiki-actions">
          <Link className="ghost" to="/system">
            {t("review.backToSystem")}
          </Link>
          <button
            type="button"
            className="ghost"
            data-testid="review-seed"
            disabled={busy !== null}
            onClick={() => void handleSeed()}
          >
            {busy === "seed" ? t("review.seeding") : t("review.seed")}
          </button>
          <button type="button" className="ghost" onClick={() => void load()}>
            {t("review.refresh")}
          </button>
        </div>
      </header>

      <article className="panel review-filters">
        <label>
          {t("review.filters.kind")}
          <select
            data-testid="review-filter-kind"
            value={kind}
            onChange={(event) =>
              setKind(event.target.value as Filter<ReviewKind>)
            }
          >
            <option value="all">{t("review.filters.allKinds")}</option>
            {KINDS.map((item) => (
              <option key={item} value={item}>
                {kindLabel(t, item)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("review.filters.tier")}
          <select
            data-testid="review-filter-tier"
            value={tier}
            onChange={(event) =>
              setTier(event.target.value as Filter<ReviewTier>)
            }
          >
            <option value="all">{t("review.filters.allTiers")}</option>
            {TIERS.map((item) => (
              <option key={item} value={item}>
                {tierLabel(t, item)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("review.filters.status")}
          <select
            data-testid="review-filter-status"
            value={status}
            onChange={(event) =>
              setStatus(event.target.value as Filter<ReviewStatus>)
            }
          >
            <option value="all">{t("review.filters.allStatuses")}</option>
            {STATUSES.map((item) => (
              <option key={item} value={item}>
                {statusLabel(t, item)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("review.filters.course")}
          <select
            data-testid="review-filter-course"
            value={course}
            onChange={(event) =>
              setCourse(event.target.value as Filter<SourceCourse>)
            }
          >
            <option value="all">{t("review.filters.allCourses")}</option>
            {COURSE_CODES.map((item) => (
              <option key={item} value={item}>
                {courseDescription(t, item)}
              </option>
            ))}
          </select>
        </label>
      </article>

      {notice ? (
        <p className="notice" data-testid="review-notice">
          {notice}
        </p>
      ) : null}
      {error ? <p className="form-error">{error}</p> : null}

      <div className="review-layout">
        <article className="panel review-queue">
          <div className="panel-heading">
            <h2>{t("review.queue.title")}</h2>
            <span className="muted">
              {t("review.queue.count", { count: items.length })}
            </span>
          </div>
          {loading ? (
            <p className="muted">{t("review.loading")}</p>
          ) : items.length === 0 ? (
            <p className="muted">{t("review.empty")}</p>
          ) : (
            <ul className="review-list" data-testid="review-items">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`review-list-item${
                      selectedId === item.id ? " selected" : ""
                    }`}
                    data-testid={`review-item-${item.id}`}
                    onClick={() => setSelectedId(item.id)}
                  >
                    <span className="review-list-heading">
                      <strong>{item.title}</strong>
                      <span className={`badge ${STATUS_CLASS[item.status]}`}>
                        {statusLabel(t, item.status)}
                      </span>
                    </span>
                    <span className="badges">
                      <span className={`badge ${TIER_CLASS[item.tier]}`}>
                        {tierLabel(t, item.tier)}
                      </span>
                      <span className="badge neutral">
                        {kindLabel(t, item.kind)}
                      </span>
                      <span className="badge neutral">
                        {item.course.toUpperCase()}
                      </span>
                    </span>
                    <span className="muted review-list-meta">
                      {t("review.requestedBy", { name: item.requester })}
                      {item.created_at
                        ? ` · ${formatDate(item.created_at, i18n.language)}`
                        : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </article>

        <article className="panel review-detail" data-testid="review-detail">
          {!detail ? (
            <p className="muted">
              {detailLoading ? t("review.detailLoading") : t("review.select")}
            </p>
          ) : (
            <>
              <div className="panel-heading">
                <div>
                  <h2>{detail.title}</h2>
                  <p className="muted review-target">
                    {t("review.target")}: <code>{detail.target_id}</code>
                  </p>
                </div>
                {detail.kind === "wiki_page" ? (
                  <Link to={`/wiki/${encodeURIComponent(detail.target_id)}`}>
                    {t("review.openPage")}
                  </Link>
                ) : null}
              </div>

              <div className="badges">
                <span className={`badge ${STATUS_CLASS[detail.status]}`}>
                  {statusLabel(t, detail.status)}
                </span>
                <span className={`badge ${TIER_CLASS[detail.tier]}`}>
                  {tierLabel(t, detail.tier)}
                </span>
                <span className="badge neutral">
                  {kindLabel(t, detail.kind)}
                </span>
                <span className="badge neutral">
                  {detail.course.toUpperCase()}
                </span>
              </div>

              <dl className="review-meta">
                <div>
                  <dt>{t("review.requester")}</dt>
                  <dd>{detail.requester}</dd>
                </div>
                <div>
                  <dt>{t("review.assignee")}</dt>
                  <dd>{detail.assignee ?? t("review.unassigned")}</dd>
                </div>
                <div>
                  <dt>{t("review.created")}</dt>
                  <dd>
                    {detail.created_at
                      ? formatDate(detail.created_at, i18n.language)
                      : "—"}
                  </dd>
                </div>
                {detail.decided_by ? (
                  <div>
                    <dt>{t("review.decidedBy")}</dt>
                    <dd>
                      {detail.decided_by}
                      {detail.decided_at
                        ? ` · ${formatDate(detail.decided_at, i18n.language)}`
                        : ""}
                    </dd>
                  </div>
                ) : null}
                {detail.commit ? (
                  <div>
                    <dt>{t("review.commit")}</dt>
                    <dd>
                      <code>{detail.commit.slice(0, 12)}</code>
                    </dd>
                  </div>
                ) : null}
              </dl>

              {detail.reason ? (
                <p className="review-reason">
                  <strong>{t("review.reasonRecorded")}</strong> {detail.reason}
                </p>
              ) : null}

              {detail.kind === "short_answer_grade" ? (
                <ShortAnswerReview
                  proposal={detail.proposal}
                  status={detail.status}
                />
              ) : (
                <>
                  <div className="review-metadata">
                    <div>
                      <span className="muted">{t("review.current")}</span>
                      <strong>{detail.current?.title ?? "—"}</strong>
                      <span className="muted">
                        {detail.current?.status
                          ? wikiStatusLabel(t, detail.current.status)
                          : ""}
                        {detail.current?.tags?.length
                          ? ` · ${detail.current.tags.join(", ")}`
                          : ""}
                      </span>
                    </div>
                    <div>
                      <span className="muted">{t("review.proposed")}</span>
                      <strong>{detail.proposed?.title ?? "—"}</strong>
                      <span className="muted">
                        {detail.proposed?.status
                          ? wikiStatusLabel(t, detail.proposed.status)
                          : ""}
                        {detail.proposed?.tags?.length
                          ? ` · ${detail.proposed.tags.join(", ")}`
                          : ""}
                      </span>
                    </div>
                  </div>

                  <h3>{t("review.diff")}</h3>
                  {detail.diff.length === 0 ? (
                    <p className="muted">{t("review.diffEmpty")}</p>
                  ) : (
                    <div className="review-diff" data-testid="review-diff">
                      {detail.diff.map((line, index) => (
                        <div
                          key={`${line.kind}-${line.old_line}-${line.new_line}-${index}`}
                          className={`review-diff-line ${line.kind}`}
                        >
                          <span className="review-line-number">
                            {line.old_line ?? ""}
                          </span>
                          <span className="review-line-number">
                            {line.new_line ?? ""}
                          </span>
                          <span className="review-line-text">
                            {line.text || " "}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}

              <section className="review-evidence">
                <h3>{t("review.evidence.title")}</h3>
                <p className="muted">
                  {t("review.evidence.summary", {
                    resolved: detail.evidence.resolved,
                    total: detail.evidence.total,
                    official: detail.evidence.official_external,
                  })}
                </p>
                {detail.evidence.block_reason ? (
                  <p className="form-error" data-testid="review-evidence-block">
                    {t("review.evidence.blocked", {
                      reason: translateCode(
                        detail.evidence.block_reason,
                        {},
                        detail.evidence.block_message ??
                          detail.evidence.block_reason,
                        t,
                      ),
                    })}
                  </p>
                ) : null}
                {detail.evidence.sources.length > 0 ? (
                  <ul className="wiki-evidence">
                    {detail.evidence.sources.map((source, index) => (
                      <li key={`${source.source_id}-${source.page}-${index}`}>
                        <div className="badges">
                          <span
                            className={`badge ${
                              source.resolved ? "ok" : "down"
                            }`}
                          >
                            {source.resolved
                              ? t("review.evidence.resolved")
                              : t("review.evidence.unresolved")}
                          </span>
                          {source.kind ? (
                            <span className="badge neutral">
                              {sourceKindLabel(t, source.kind)}
                            </span>
                          ) : null}
                          {source.citation_anchor ? (
                            <Link to={source.citation_anchor}>
                              {t("review.evidence.open")}
                            </Link>
                          ) : null}
                        </div>
                        <span className="muted">
                          {source.title ?? source.source_id}
                          {source.page ? ` · ${source.page}` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="muted">{t("review.evidence.none")}</p>
                )}
              </section>

              <section className="review-audit">
                <h3>{t("review.audit.title")}</h3>
                {detail.audit.length === 0 ? (
                  <p className="muted">{t("review.audit.empty")}</p>
                ) : (
                  <ol className="review-audit-list">
                    {detail.audit.map((entry, index) => (
                      <li key={`${entry.action}-${index}`}>
                        <strong>{auditLabel(t, entry.action)}</strong>
                        <span className="muted">
                          {" · "}
                          {entry.actor}
                          {entry.created_at
                            ? ` · ${formatDate(entry.created_at, i18n.language)}`
                            : ""}
                          {typeof entry.details.reason === "string" &&
                          entry.details.reason
                            ? ` · ${entry.details.reason}`
                            : ""}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
              </section>

              {detail.status === "pending" ? (
                <section className="review-decision">
                  <label>
                    {t("review.reason")}
                    <textarea
                      data-testid="review-reason"
                      rows={3}
                      value={reason}
                      placeholder={t("review.reasonPlaceholder")}
                      onChange={(event) => setReason(event.target.value)}
                    />
                  </label>
                  {approveBlocked ? (
                    <p className="form-error" data-testid="review-approve-blocked">
                      {t("review.approveBlocked")}
                    </p>
                  ) : null}
                  {actionError ? <p className="form-error">{actionError}</p> : null}
                  <div className="wiki-actions">
                    <button
                      type="button"
                      data-testid="review-approve"
                      disabled={busy !== null || approveBlocked}
                      onClick={() => void handleDecision("approved")}
                    >
                      {busy === "approved"
                        ? t("review.approving")
                        : t("review.approve")}
                    </button>
                    <button
                      type="button"
                      className="ghost"
                      data-testid="review-request-changes"
                      disabled={busy !== null}
                      onClick={() => void handleDecision("changes_requested")}
                    >
                      {busy === "changes_requested"
                        ? t("review.requestingChanges")
                        : t("review.requestChanges")}
                    </button>
                    <button
                      type="button"
                      className="ghost"
                      data-testid="review-reject"
                      disabled={busy !== null}
                      onClick={() => void handleDecision("rejected")}
                    >
                      {busy === "rejected"
                        ? t("review.rejecting")
                        : t("review.reject")}
                    </button>
                  </div>
                </section>
              ) : actionError ? (
                <p className="form-error">{actionError}</p>
              ) : null}
            </>
          )}
        </article>
      </div>
    </section>
  );
}
