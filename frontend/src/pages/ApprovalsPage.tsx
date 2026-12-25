import { useCallback, useEffect, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  CircleX,
  FileText,
  FlaskConical,
  Inbox,
  MessageSquare,
  RefreshCw,
  SearchX,
} from "lucide-react";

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
import {
  Badge,
  type BadgeProps,
} from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Label } from "../components/ui/label";
import { NativeSelect } from "../components/ui/native-select";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/state";
import { Textarea } from "../components/ui/input";
import { cn } from "../lib/utils";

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

type ReviewBadgeVariant = NonNullable<BadgeProps["variant"]>;

const STATUS_BADGE: Record<ReviewStatus, ReviewBadgeVariant> = {
  pending: "warning",
  approved: "success",
  rejected: "destructive",
  changes_requested: "warning",
  withdrawn: "muted",
};

const TIER_BADGE: Record<ReviewTier, ReviewBadgeVariant> = {
  normal: "outline",
  "exam-critical": "destructive",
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

const eyebrowClass =
  "m-0 text-xs font-bold uppercase tracking-[0.18em] text-primary";
const mutedClass = "m-0 text-sm leading-relaxed text-muted-foreground";
const sectionTitleClass =
  "m-0 text-sm font-semibold tracking-tight text-foreground";
const metaLabelClass =
  "text-[10px] font-semibold uppercase tracking-wide text-muted-foreground";
const metaValueClass =
  "m-0 break-words text-xs font-medium text-foreground";
const filterLabelClass =
  "grid gap-1.5 text-xs font-semibold text-muted-foreground";
const linkClass =
  "text-xs font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2";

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

function StatusBadge({ status }: { status: ReviewStatus }) {
  const { t } = useTranslation();
  return (
    <Badge variant={STATUS_BADGE[status]} className="shrink-0">
      {statusLabel(t, status)}
    </Badge>
  );
}

function TierBadge({ tier }: { tier: ReviewTier }) {
  const { t } = useTranslation();
  return <Badge variant={TIER_BADGE[tier]}>{tierLabel(t, tier)}</Badge>;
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
    <section className="grid gap-6" data-testid="review-page">
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className={eyebrowClass}>{t("review.eyebrow")}</p>
          <h1 className="m-0 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            {t("review.title")}
          </h1>
          <p className={mutedClass}>{t("review.lead")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link to="/system">
              <ArrowLeft aria-hidden="true" />
              {t("review.backToSystem")}
            </Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="review-seed"
            disabled={busy !== null}
            onClick={() => void handleSeed()}
          >
            <FlaskConical aria-hidden="true" />
            {busy === "seed" ? t("review.seeding") : t("review.seed")}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void load()}
          >
            <RefreshCw aria-hidden="true" />
            {t("review.refresh")}
          </Button>
        </div>
      </header>

      <Card className="grid gap-3 p-4">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <label className={filterLabelClass}>
            <span>{t("review.filters.kind")}</span>
            <NativeSelect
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
            </NativeSelect>
          </label>
          <label className={filterLabelClass}>
            <span>{t("review.filters.tier")}</span>
            <NativeSelect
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
            </NativeSelect>
          </label>
          <label className={filterLabelClass}>
            <span>{t("review.filters.status")}</span>
            <NativeSelect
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
            </NativeSelect>
          </label>
          <label className={filterLabelClass}>
            <span>{t("review.filters.course")}</span>
            <NativeSelect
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
            </NativeSelect>
          </label>
        </div>
      </Card>

      {notice ? (
        <p
          role="status"
          className="m-0 flex items-start gap-2 rounded-lg border border-primary/40 bg-accent px-3 py-2 text-sm font-medium text-accent-foreground"
          data-testid="review-notice"
        >
          <CheckCircle2
            className="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          <span>{notice}</span>
        </p>
      ) : null}
      {error ? <ErrorState message={error} testId="review-error" /> : null}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(16rem,22rem)_minmax(0,1fr)]">
        <Card className="grid content-start gap-3 p-4 lg:sticky lg:top-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="m-0 text-base font-semibold tracking-tight text-foreground">
              {t("review.queue.title")}
            </h2>
            <Badge variant="muted">
              {t("review.queue.count", { count: items.length })}
            </Badge>
          </div>

          {loading ? (
            <LoadingState
              label={t("review.loading")}
              testId="review-loading"
              className="py-6"
            />
          ) : items.length === 0 ? (
            <EmptyState
              title={t("review.empty")}
              icon={SearchX}
              testId="review-empty"
              className="py-6"
            />
          ) : (
            <ul
              className="m-0 grid list-none gap-2 p-0"
              data-testid="review-items"
            >
              {items.map((item) => {
                const selected = selectedId === item.id;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      aria-pressed={selected}
                      className={cn(
                        "grid w-full cursor-pointer gap-1.5 rounded-lg border px-3 py-2.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
                        selected
                          ? "border-primary bg-accent text-accent-foreground shadow-sm"
                          : "border-border bg-card text-foreground hover:border-primary/50 hover:bg-accent/50",
                      )}
                      data-testid={`review-item-${item.id}`}
                      onClick={() => setSelectedId(item.id)}
                    >
                      <span className="flex items-start justify-between gap-2">
                        <strong className="min-w-0 break-words text-sm font-semibold leading-snug text-foreground">
                          {item.title}
                        </strong>
                        <StatusBadge status={item.status} />
                      </span>
                      <span className="flex flex-wrap items-center gap-1">
                        <TierBadge tier={item.tier} />
                        <Badge variant="muted">
                          {kindLabel(t, item.kind)}
                        </Badge>
                        <Badge variant="muted">
                          {item.course.toUpperCase()}
                        </Badge>
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        {t("review.requestedBy", { name: item.requester })}
                        {item.created_at
                          ? ` · ${formatDate(item.created_at, i18n.language)}`
                          : ""}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card
          className="grid content-start gap-4 p-5"
          data-testid="review-detail"
        >
          {!detail ? (
            detailLoading ? (
              <LoadingState
                label={t("review.detailLoading")}
                testId="review-detail-loading"
              />
            ) : (
              <EmptyState
                title={t("review.select")}
                icon={Inbox}
                testId="review-detail-empty"
              />
            )
          ) : (
            <>
              <div className="flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-1.5">
                  <h2 className="m-0 break-words text-xl font-bold tracking-tight text-foreground">
                    {detail.title}
                  </h2>
                  <p className="m-0 text-xs text-muted-foreground">
                    {t("review.target")}:{" "}
                    <code className="break-all rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground">
                      {detail.target_id}
                    </code>
                  </p>
                </div>
                {detail.kind === "wiki_page" ? (
                  <Button
                    asChild
                    variant="outline"
                    size="sm"
                    className="self-start"
                  >
                    <Link to={`/wiki/${encodeURIComponent(detail.target_id)}`}>
                      <FileText aria-hidden="true" />
                      {t("review.openPage")}
                    </Link>
                  </Button>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <StatusBadge status={detail.status} />
                <TierBadge tier={detail.tier} />
                <Badge variant="muted">{kindLabel(t, detail.kind)}</Badge>
                <Badge variant="muted">
                  {detail.course.toUpperCase()}
                </Badge>
              </div>

              <dl className="m-0 grid grid-cols-2 gap-3 rounded-lg border border-border bg-muted/30 p-3 sm:grid-cols-3">
                <div className="grid gap-0.5">
                  <dt className={metaLabelClass}>{t("review.requester")}</dt>
                  <dd className={metaValueClass}>{detail.requester}</dd>
                </div>
                <div className="grid gap-0.5">
                  <dt className={metaLabelClass}>{t("review.assignee")}</dt>
                  <dd className={metaValueClass}>
                    {detail.assignee ?? t("review.unassigned")}
                  </dd>
                </div>
                <div className="grid gap-0.5">
                  <dt className={metaLabelClass}>{t("review.created")}</dt>
                  <dd className={metaValueClass}>
                    {detail.created_at
                      ? formatDate(detail.created_at, i18n.language)
                      : "—"}
                  </dd>
                </div>
                {detail.decided_by ? (
                  <div className="grid gap-0.5">
                    <dt className={metaLabelClass}>
                      {t("review.decidedBy")}
                    </dt>
                    <dd className={metaValueClass}>
                      {detail.decided_by}
                      {detail.decided_at
                        ? ` · ${formatDate(detail.decided_at, i18n.language)}`
                        : ""}
                    </dd>
                  </div>
                ) : null}
                {detail.commit ? (
                  <div className="grid gap-0.5">
                    <dt className={metaLabelClass}>{t("review.commit")}</dt>
                    <dd className={metaValueClass}>
                      <code className="font-mono">
                        {detail.commit.slice(0, 12)}
                      </code>
                    </dd>
                  </div>
                ) : null}
              </dl>

              {detail.reason ? (
                <p className="m-0 border-l-4 border-border bg-muted/40 px-3 py-2 text-sm leading-relaxed text-foreground">
                  <strong>{t("review.reasonRecorded")}</strong>{" "}
                  {detail.reason}
                </p>
              ) : null}

              {detail.kind === "short_answer_grade" ? (
                <ShortAnswerReview
                  proposal={detail.proposal}
                  status={detail.status}
                />
              ) : (
                <>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="grid gap-1 rounded-lg border border-border bg-muted/30 p-3">
                      <span className={metaLabelClass}>
                        {t("review.current")}
                      </span>
                      <strong className="break-words text-sm font-semibold text-foreground">
                        {detail.current?.title ?? "—"}
                      </strong>
                      <span className="text-xs text-muted-foreground">
                        {detail.current?.status
                          ? wikiStatusLabel(t, detail.current.status)
                          : ""}
                        {detail.current?.tags?.length
                          ? ` · ${detail.current.tags.join(", ")}`
                          : ""}
                      </span>
                    </div>
                    <div className="grid gap-1 rounded-lg border border-border bg-muted/30 p-3">
                      <span className={metaLabelClass}>
                        {t("review.proposed")}
                      </span>
                      <strong className="break-words text-sm font-semibold text-foreground">
                        {detail.proposed?.title ?? "—"}
                      </strong>
                      <span className="text-xs text-muted-foreground">
                        {detail.proposed?.status
                          ? wikiStatusLabel(t, detail.proposed.status)
                          : ""}
                        {detail.proposed?.tags?.length
                          ? ` · ${detail.proposed.tags.join(", ")}`
                          : ""}
                      </span>
                    </div>
                  </div>

                  <section className="grid gap-2">
                    <h3 className={sectionTitleClass}>{t("review.diff")}</h3>
                    {detail.diff.length === 0 ? (
                      <p className="m-0 text-sm text-muted-foreground">
                        {t("review.diffEmpty")}
                      </p>
                    ) : (
                      <div
                        className="overflow-x-auto rounded-lg border border-border bg-card font-mono text-xs"
                        data-testid="review-diff"
                      >
                        {detail.diff.map((line, index) => (
                          <div
                            key={`${line.kind}-${line.old_line}-${line.new_line}-${index}`}
                            className={cn(
                              "grid min-w-[28rem] grid-cols-[3rem_3rem_minmax(0,1fr)]",
                              line.kind === "added" && "bg-success-soft",
                              line.kind === "removed" && "bg-destructive-soft",
                              line.kind === "equal" && "text-muted-foreground",
                            )}
                          >
                            <span className="select-none border-r border-border px-1.5 py-0.5 text-right text-muted-foreground">
                              {line.old_line ?? ""}
                            </span>
                            <span className="select-none border-r border-border px-1.5 py-0.5 text-right text-muted-foreground">
                              {line.new_line ?? ""}
                            </span>
                            <span className="whitespace-pre-wrap break-words px-2 py-0.5">
                              {line.kind === "added" ? (
                                <span
                                  className="mr-1 text-success"
                                  aria-hidden="true"
                                >
                                  +
                                </span>
                              ) : line.kind === "removed" ? (
                                <span
                                  className="mr-1 text-destructive"
                                  aria-hidden="true"
                                >
                                  −
                                </span>
                              ) : null}
                              {line.text || " "}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </section>
                </>
              )}

              <section className="grid gap-2 border-t border-border pt-4">
                <h3 className={sectionTitleClass}>
                  {t("review.evidence.title")}
                </h3>
                <p className="m-0 text-xs text-muted-foreground">
                  {t("review.evidence.summary", {
                    resolved: detail.evidence.resolved,
                    total: detail.evidence.total,
                    official: detail.evidence.official_external,
                  })}
                </p>
                {detail.evidence.block_reason ? (
                  <ErrorState
                    message={t("review.evidence.blocked", {
                      reason: translateCode(
                        detail.evidence.block_reason,
                        {},
                        detail.evidence.block_message ??
                          detail.evidence.block_reason,
                        t,
                      ),
                    })}
                    testId="review-evidence-block"
                  />
                ) : null}
                {detail.evidence.sources.length > 0 ? (
                  <ul className="m-0 grid list-none gap-2 p-0">
                    {detail.evidence.sources.map((source, index) => (
                      <li
                        key={`${source.source_id}-${source.page}-${index}`}
                        className="grid gap-1 rounded-lg border border-border bg-muted/30 px-3 py-2 text-sm"
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge
                            variant={
                              source.resolved ? "success" : "destructive"
                            }
                          >
                            {source.resolved
                              ? t("review.evidence.resolved")
                              : t("review.evidence.unresolved")}
                          </Badge>
                          {source.kind ? (
                            <Badge variant="muted">
                              {sourceKindLabel(t, source.kind)}
                            </Badge>
                          ) : null}
                          {source.citation_anchor ? (
                            <Link
                              className={linkClass}
                              to={source.citation_anchor}
                            >
                              {t("review.evidence.open")}
                            </Link>
                          ) : null}
                        </div>
                        <span className="break-all text-xs text-muted-foreground">
                          {source.title ?? source.source_id}
                          {source.page ? ` · ${source.page}` : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="m-0 text-sm text-muted-foreground">
                    {t("review.evidence.none")}
                  </p>
                )}
              </section>

              <section className="grid gap-2 border-t border-border pt-4">
                <h3 className={sectionTitleClass}>
                  {t("review.audit.title")}
                </h3>
                {detail.audit.length === 0 ? (
                  <p className="m-0 text-sm text-muted-foreground">
                    {t("review.audit.empty")}
                  </p>
                ) : (
                  <ol className="m-0 grid list-none gap-1.5 p-0 text-xs">
                    {detail.audit.map((entry, index) => (
                      <li
                        key={`${entry.action}-${index}`}
                        className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 rounded-md bg-muted/30 px-2.5 py-1.5"
                      >
                        <strong className="font-semibold text-foreground">
                          {auditLabel(t, entry.action)}
                        </strong>
                        <span className="text-muted-foreground">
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
                <section className="grid gap-3 border-t border-border pt-4">
                  <div className="grid gap-1.5">
                    <Label htmlFor="review-reason">{t("review.reason")}</Label>
                    <Textarea
                      id="review-reason"
                      data-testid="review-reason"
                      rows={3}
                      value={reason}
                      placeholder={t("review.reasonPlaceholder")}
                      onChange={(event) => setReason(event.target.value)}
                    />
                  </div>
                  {approveBlocked ? (
                    <p
                      role="alert"
                      className="m-0 rounded-lg border border-warning/40 bg-warning-soft px-3 py-2 text-sm text-warning"
                      data-testid="review-approve-blocked"
                    >
                      {t("review.approveBlocked")}
                    </p>
                  ) : null}
                  {actionError ? (
                    <ErrorState
                      message={actionError}
                      testId="review-action-error"
                    />
                  ) : null}
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      data-testid="review-approve"
                      disabled={busy !== null || approveBlocked}
                      aria-busy={busy === "approved"}
                      onClick={() => void handleDecision("approved")}
                    >
                      <CheckCircle2 aria-hidden="true" />
                      {busy === "approved"
                        ? t("review.approving")
                        : t("review.approve")}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      data-testid="review-request-changes"
                      disabled={busy !== null}
                      aria-busy={busy === "changes_requested"}
                      onClick={() => void handleDecision("changes_requested")}
                    >
                      <MessageSquare aria-hidden="true" />
                      {busy === "changes_requested"
                        ? t("review.requestingChanges")
                        : t("review.requestChanges")}
                    </Button>
                    <Button
                      type="button"
                      variant="destructive"
                      data-testid="review-reject"
                      disabled={busy !== null}
                      aria-busy={busy === "rejected"}
                      onClick={() => void handleDecision("rejected")}
                    >
                      <CircleX aria-hidden="true" />
                      {busy === "rejected"
                        ? t("review.rejecting")
                        : t("review.reject")}
                    </Button>
                  </div>
                </section>
              ) : actionError ? (
                <ErrorState
                  message={actionError}
                  testId="review-action-error"
                />
              ) : null}
            </>
          )}
        </Card>
      </div>
    </section>
  );
}
