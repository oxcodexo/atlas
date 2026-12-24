"""Review queue for wiki pages, quiz items, and exam simulations.

A review item records the proposed change, who asked for the review, and the
human decision. Wiki decisions are applied through :class:`atlas.wiki.WikiService`
so the page frontmatter and Git history change together. Every decision also
writes an audit row.
"""

from __future__ import annotations

import difflib
import json
import uuid
from datetime import datetime
from typing import Any, Literal, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.config import Settings
from atlas.evidence import (
    CitationSnapshotResolver,
    EvidenceRecord,
    EvidenceResolver,
    has_valid_bbox,
)
from atlas.models import AuditLog, Quiz, QuizAttempt, QuizItem, ReviewItem, utcnow
from atlas.progress import GradedAnswer
from atlas.progress import record_attempt as record_mastery_attempt
from atlas.sensitivity import may_leave_machine
from atlas.wiki import (
    EVIDENCE_TYPES,
    OFFICIAL_SOURCE_KINDS,
    WikiConflict,
    WikiError,
    WikiNotFound,
    WikiPageLocked,
    WikiPageRecord,
    WikiService,
    WikiValidationError,
    apply_proposal,
    ensure_valid_page,
    isoformat,
    json_safe,
    page_content_hash,
)

REVIEW_KINDS = ("wiki_page", "quiz_item", "short_answer_grade", "exam_simulation")
REVIEW_TIERS = ("normal", "exam-critical")
REVIEW_DECISIONS = ("approved", "rejected", "changes_requested")
ReviewStatus = Literal["pending", "approved", "rejected", "changes_requested", "withdrawn"]
WIKI_PROPOSAL_KEYS = {"title", "body", "tags", "concepts", "sources"}
EVIDENCE_BLOCK_MESSAGES = {
    "review.evidence.missing": "No evidence records were supplied.",
    "review.evidence.broken": ("None of the supplied evidence records resolve to a source page."),
    "review.evidence.invalid": (
        "The cited evidence resolves, but its quote or bounding box is invalid."
    ),
    "review.evidence.not_official": (
        "Evidence resolves, but none of it comes from an official course "
        "source or an external reference."
    ),
}


class ReviewError(WikiError):
    """Stable review-domain error translated by the API layer."""


def _iso(value: datetime | None) -> str | None:
    return isoformat(value)


def _diff_lines(old_text: str, new_text: str) -> list[dict[str, Any]]:
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    diff: list[dict[str, Any]] = []

    def append(kind: str, text: str, old_line: int | None, new_line: int | None) -> None:
        diff.append(
            {
                "kind": kind,
                "text": text,
                "old_line": old_line,
                "new_line": new_line,
            }
        )

    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(old_end - old_start):
                append(
                    "equal",
                    old_lines[old_start + offset],
                    old_start + offset + 1,
                    new_start + offset + 1,
                )
        elif tag == "delete":
            for offset in range(old_end - old_start):
                append("removed", old_lines[old_start + offset], old_start + offset + 1, None)
        elif tag == "insert":
            for offset in range(new_end - new_start):
                append("added", new_lines[new_start + offset], None, new_start + offset + 1)
        else:  # replace
            for offset in range(old_end - old_start):
                append("removed", old_lines[old_start + offset], old_start + offset + 1, None)
            for offset in range(new_end - new_start):
                append("added", new_lines[new_start + offset], None, new_start + offset + 1)
    return diff


def _collect_evidence(value: Any, found: list[EvidenceRecord]) -> None:
    if isinstance(value, dict):
        if "source_id" in value and "page" in value:
            source_id = value.get("source_id")
            page_number = value.get("page")
            if isinstance(source_id, str) and source_id:
                found.append(
                    EvidenceRecord(
                        source_id=source_id,
                        page=page_number if isinstance(page_number, int) else None,
                        quote=str(value.get("quote") or ""),
                        bbox=(
                            [float(number) for number in cast(list[float], value["bbox"])]
                            if has_valid_bbox(value.get("bbox"))
                            else []
                        ),
                    )
                )
            return
        for item in value.values():
            _collect_evidence(item, found)
    elif isinstance(value, list):
        for item in value:
            _collect_evidence(item, found)


def _page_content(page: WikiPageRecord) -> dict[str, Any]:
    return {
        "title": page.title,
        "body": page.body,
        "tags": page.tags,
        "concepts": page.concepts,
        "sources": page.sources,
        "status": page.status,
        "path": page.path,
    }


def _proposed_page_content(page: WikiPageRecord, proposal: dict[str, Any]) -> dict[str, Any]:
    content = _page_content(apply_proposal(page, proposal))
    content["status"] = "approved"
    return content


def _content_text(content: dict[str, Any]) -> str:
    """Render reviewable content as line-oriented text for a readable diff."""

    tags = ", ".join(str(item) for item in content.get("tags") or [])
    concepts = ", ".join(str(item) for item in content.get("concepts") or [])
    sources = json.dumps(
        content.get("sources") or [],
        ensure_ascii=False,
        sort_keys=True,
    )
    return "\n".join(
        [
            f"title: {content.get('title') or ''}",
            f"tags: {tags}",
            f"concepts: {concepts}",
            f"sources: {sources}",
            f"status: {content.get('status') or ''}",
            "",
            str(content.get("body") or ""),
        ]
    )


class ReviewService:
    """Queue, diff, decide, and audit review items."""

    def __init__(self, settings: Settings, wiki: WikiService) -> None:
        self.settings = settings
        self.wiki = wiki
        self.public_base_url = settings.public_base_url

    async def list_items(
        self,
        session: AsyncSession,
        *,
        kind: str | None = None,
        tier: str | None = None,
        status: str | None = None,
        course: str | None = None,
        target_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        statement = select(ReviewItem)
        if kind is not None:
            statement = statement.where(ReviewItem.kind == kind)
        if tier is not None:
            statement = statement.where(ReviewItem.tier == tier)
        if status is not None:
            statement = statement.where(ReviewItem.status == status)
        if course is not None:
            statement = statement.where(ReviewItem.course == course)
        if target_id is not None:
            statement = statement.where(ReviewItem.target_id == target_id)
        statement = statement.order_by(ReviewItem.created_at.desc(), ReviewItem.id).limit(limit)
        rows = list(await session.scalars(statement))
        snapshots = CitationSnapshotResolver(session)
        return [await self._summary(row, snapshots) for row in rows]

    async def count_pending(self, session: AsyncSession) -> int:
        value = await session.scalar(
            select(func.count()).select_from(ReviewItem).where(ReviewItem.status == "pending")
        )
        return int(value or 0)

    async def get_item(self, session: AsyncSession, item_id: uuid.UUID) -> dict[str, Any]:
        row = await session.get(ReviewItem, item_id)
        if row is None:
            raise ReviewError(
                "review.item_not_found",
                "The review item was not found.",
                status_code=404,
                details={"review_item_id": str(item_id)},
            )
        return await self._detail(session, row)

    async def submit(
        self,
        session: AsyncSession,
        *,
        actor: str,
        kind: str,
        target_id: str,
        tier: str = "normal",
        title: str | None = None,
        course: str | None = None,
        assignee: str | None = None,
        reason: str | None = None,
        proposal: dict[str, Any] | None = None,
        commit: bool = True,
    ) -> dict[str, Any]:
        if kind not in REVIEW_KINDS:
            raise ReviewError(
                "review.invalid_kind",
                "The review kind is not supported.",
                status_code=422,
                details={"kind": kind, "supported": list(REVIEW_KINDS)},
            )
        if tier not in REVIEW_TIERS:
            raise ReviewError(
                "review.invalid_tier",
                "The review tier is not supported.",
                status_code=422,
                details={"tier": tier, "supported": list(REVIEW_TIERS)},
            )
        if not target_id.strip():
            raise ReviewError(
                "review.invalid_target",
                "A review target is required.",
                status_code=422,
            )

        proposal_content = dict(proposal or {})
        page: WikiPageRecord | None = None
        base_content_hash: str | None = None
        if kind == "wiki_page":
            page = await self._find_page(target_id)
            if page.status == "withdrawn":
                raise ReviewError(
                    "review.page_withdrawn",
                    "A withdrawn page cannot enter review.",
                    status_code=409,
                    details={"page_id": page.id},
                )
            if page.status == "deprecated":
                raise ReviewError(
                    "review.page_deprecated",
                    "A deprecated page cannot enter review.",
                    status_code=409,
                    details={"page_id": page.id},
                )
            self._validate_wiki_proposal(
                page,
                proposal_content,
                require_change=page.status == "approved",
            )
            if page.frontmatter.get("exam_critical") is True:
                tier = "exam-critical"
            base_content_hash = page_content_hash(page)
            course = page.course
            title = title or str(proposal_content.get("title") or page.title)
        else:
            if not title or not title.strip():
                raise ReviewError(
                    "review.title_required",
                    "A title is required for this review item.",
                    status_code=422,
                )
            if course is None:
                raw_course = proposal_content.get("course")
                course = str(raw_course) if isinstance(raw_course, str) else None
            if not course:
                raise ReviewError(
                    "review.course_required",
                    "A course is required for this review item.",
                    status_code=422,
                )
            title = title.strip()

        pending = await session.scalar(
            select(ReviewItem).where(
                ReviewItem.kind == kind,
                ReviewItem.target_id == target_id,
                ReviewItem.status == "pending",
            )
        )
        if pending is not None:
            raise ReviewError(
                "review.item_exists",
                "This target already has a pending review item.",
                status_code=409,
                details={
                    "review_item_id": str(pending.id),
                    "kind": kind,
                    "target_id": target_id,
                },
            )

        row = ReviewItem(
            kind=kind,
            target_id=target_id,
            course=course,
            tier=tier,
            status="pending",
            title=title,
            requester=actor,
            assignee=assignee or actor,
            reason=reason.strip() if reason and reason.strip() else None,
            proposed_content=json_safe(proposal_content),
            base_content_hash=base_content_hash,
        )
        session.add(row)
        await session.flush()
        self._audit(
            session,
            actor=actor,
            action="review.submit",
            row=row,
            details={
                "kind": kind,
                "target_id": target_id,
                "tier": tier,
                "reason": row.reason,
            },
        )
        if commit:
            await session.commit()
        return await self._detail(session, row)

    async def decide(
        self,
        session: AsyncSession,
        *,
        actor: str,
        item_id: uuid.UUID,
        decision: Literal["approved", "rejected", "changes_requested"],
        reason: str | None = None,
    ) -> dict[str, Any]:
        if decision not in REVIEW_DECISIONS:
            raise ReviewError(
                "review.invalid_decision",
                "The review decision is not supported.",
                status_code=422,
                details={"decision": decision, "supported": list(REVIEW_DECISIONS)},
            )
        row = await session.get(ReviewItem, item_id)
        if row is None:
            raise ReviewError(
                "review.item_not_found",
                "The review item was not found.",
                status_code=404,
                details={"review_item_id": str(item_id)},
            )
        if row.status != "pending":
            raise ReviewError(
                "review.item_closed",
                "This review item has already been decided.",
                status_code=409,
                details={"review_item_id": str(row.id), "status": row.status},
            )
        if decision != "approved" and not (reason and reason.strip()):
            raise ReviewError(
                "review.reason_required",
                "A reason is required for this decision.",
                status_code=422,
                details={"decision": decision},
            )

        evidence = await self._evidence_status(session, row)
        if decision == "approved" and evidence["required"] and not evidence["satisfied"]:
            raise ReviewError(
                "review.evidence_required",
                "Approval requires at least one valid evidence record. Exam-critical "
                "pages require official or external evidence.",
                status_code=409,
                details=evidence,
            )

        commit: str | None = None
        page: WikiPageRecord | None = None
        quiz: Quiz | None = None
        mastery_applied = False
        now = utcnow()
        if decision == "approved" and row.kind == "wiki_page":
            page = await self._find_page(row.target_id)
            page, _lint, commit = await self.wiki.approve_from_review(
                session,
                actor=actor,
                page_id=row.target_id,
                proposal=dict(row.proposed_content or {}),
                base_content_hash=row.base_content_hash,
            )
        elif row.kind == "quiz_item" and decision in ("approved", "rejected"):
            quiz_item = await self._find_quiz_item(session, row.target_id)
            if quiz_item is not None:
                quiz = await session.get(Quiz, quiz_item.quiz_id)
                if quiz is None:
                    raise ReviewError(
                        "review.target_not_found",
                        "The quiz for this review item was not found.",
                        status_code=404,
                        details={"target_id": row.target_id},
                    )
                quiz_item.status = "approved" if decision == "approved" else "rejected"
                await session.flush()
                statuses = list(
                    await session.scalars(
                        select(QuizItem.status).where(QuizItem.quiz_id == quiz.id)
                    )
                )
                if decision == "rejected":
                    quiz.status = "failed"
                    quiz.error = {
                        "code": "quiz.review_rejected",
                        "message": "A reviewer rejected an item, so this quiz cannot be used.",
                        "attempts": int((quiz.provenance or {}).get("attempts") or 0),
                        "validation_errors": [],
                        "raw_attempts": [],
                        "failed_at": isoformat(now),
                    }
                elif statuses and all(status == "approved" for status in statuses):
                    quiz.status = "approved"
                    quiz.error = None
                else:
                    quiz.status = "pending_review"
                quiz.provenance = json_safe(
                    {
                        **dict(quiz.provenance or {}),
                        "status": quiz.status,
                        "reviewed_at": isoformat(now),
                    }
                )
                quiz.updated_at = now
        elif row.kind == "short_answer_grade":
            mastery_applied = await self._decide_short_answer_grade(
                session,
                row=row,
                decision=decision,
                actor=actor,
                now=now,
            )

        row.status = decision
        row.decision = decision
        row.decided_by = actor
        row.decided_at = now
        row.reason = reason.strip() if reason and reason.strip() else row.reason
        row.updated_at = now
        self._audit(
            session,
            actor=actor,
            action=f"review.{decision}",
            row=row,
            details={
                "kind": row.kind,
                "target_id": row.target_id,
                "tier": row.tier,
                "decision": decision,
                "reason": row.reason,
                "reviewer": actor,
                "decided_at": _iso(now),
                "commit": commit,
                "page_id": page.id if page is not None else None,
                "quiz_id": str(quiz.id) if quiz is not None else None,
                "quiz_status": quiz.status if quiz is not None else None,
                "mastery_applied": mastery_applied,
            },
        )
        await session.commit()
        detail = await self._detail(session, row)
        detail["commit"] = commit
        return detail

    async def approve_page_now(
        self,
        session: AsyncSession,
        *,
        actor: str,
        page_id: str,
        reason: str | None = None,
    ) -> tuple[WikiPageRecord, dict[str, Any], str | None, dict[str, Any]]:
        """Approve a draft from the wiki page, still applying the review rules."""

        page = await self._find_page(page_id)
        if page.status == "approved":
            raise WikiConflict(
                "wiki.status_unchanged",
                "The page is already approved.",
                details={"page_id": page.id, "status": "approved"},
            )
        if page.status in ("deprecated", "withdrawn"):
            raise WikiPageLocked(page.id, page.status)

        pending = await session.scalar(
            select(ReviewItem).where(
                ReviewItem.kind == "wiki_page",
                ReviewItem.target_id == page.id,
                ReviewItem.status == "pending",
            )
        )
        if pending is None:
            tier = "exam-critical" if page.frontmatter.get("exam_critical") is True else "normal"
            await self.submit(
                session,
                actor=actor,
                kind="wiki_page",
                target_id=page.id,
                tier=tier,
                reason=reason or "Approved from the wiki page.",
            )
            pending = await session.scalar(
                select(ReviewItem).where(
                    ReviewItem.kind == "wiki_page",
                    ReviewItem.target_id == page.id,
                    ReviewItem.status == "pending",
                )
            )
        if pending is None:
            raise ReviewError(
                "review.submit_failed",
                "The review item could not be created.",
                status_code=500,
                details={"page_id": page.id},
            )

        result = await self.decide(
            session,
            actor=actor,
            item_id=pending.id,
            decision="approved",
            reason=reason or pending.reason or "Approved from the wiki page.",
        )
        approved = await self._find_page(page.id)
        lint = await self.wiki.lint(session)
        return approved, lint, result.get("commit"), result

    async def seed_demo(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str = "ada",
    ) -> dict[str, Any]:
        """Create (or reuse) a seeded AI draft and its pending review item."""

        pending = await session.scalar(
            select(ReviewItem)
            .where(
                ReviewItem.kind == "wiki_page",
                ReviewItem.status == "pending",
                ReviewItem.title.like("Review queue demo%"),
            )
            .order_by(ReviewItem.created_at.desc())
        )
        if pending is not None:
            return await self._detail(session, pending)

        body = (
            "# Recursion\n\n"
            "A recursive function calls itself until it reaches a base case.\n\n"
            "- The base case stops the recursion.\n"
            "- Each recursive call moves closer to the base case.\n\n"
            "_This seeded draft demonstrates the review queue._"
        )
        page, _lint, _commit = await self.wiki.create_draft_page(
            session,
            actor="atlas",
            course=course,
            page_type="note",
            title="Review queue demo",
            body=body,
            origin="ai",
            ai_generated=True,
            concepts=[f"{course}.concept.recursion"],
            tags=["demo", "recursion"],
        )
        row = ReviewItem(
            kind="wiki_page",
            target_id=page.id,
            course=page.course,
            tier="normal",
            status="pending",
            title=page.title,
            requester="atlas",
            assignee=actor,
            reason="Seeded draft for demonstrating the review queue.",
            proposed_content={},
            base_content_hash=page_content_hash(page),
        )
        session.add(row)
        await session.flush()
        self._audit(
            session,
            actor=actor,
            action="review.submit",
            row=row,
            details={
                "kind": row.kind,
                "target_id": row.target_id,
                "tier": row.tier,
                "seeded": True,
            },
        )
        await session.commit()
        return await self._detail(session, row)

    async def _find_page(self, page_id: str) -> WikiPageRecord:
        try:
            return self.wiki.repository.find(page_id)
        except WikiNotFound as exc:
            raise ReviewError(
                "review.target_not_found",
                "The review target was not found.",
                status_code=404,
                details={"target_id": page_id},
            ) from exc

    async def _find_quiz_item(self, session: AsyncSession, target_id: str) -> QuizItem | None:
        try:
            item_id = uuid.UUID(target_id)
        except ValueError:
            return None
        return await session.get(QuizItem, item_id)

    def _validate_wiki_proposal(
        self,
        page: WikiPageRecord,
        proposal: dict[str, Any],
        *,
        require_change: bool,
    ) -> None:
        if require_change and not proposal:
            raise ReviewError(
                "review.proposal_required",
                "An approved page needs a proposed change before it can enter review.",
                status_code=422,
                details={"page_id": page.id},
            )
        unknown = set(proposal) - WIKI_PROPOSAL_KEYS
        if unknown:
            raise ReviewError(
                "review.invalid_proposal",
                "The proposed change contains unsupported fields.",
                status_code=422,
                details={"page_id": page.id, "unknown": sorted(unknown)},
            )
        if "title" in proposal:
            title = proposal["title"]
            if not isinstance(title, str) or not title.strip():
                raise ReviewError(
                    "review.invalid_proposal",
                    "The proposed title must be a non-empty string.",
                    status_code=422,
                    details={"page_id": page.id, "field": "title"},
                )
        if "body" in proposal and not isinstance(proposal["body"], str):
            raise ReviewError(
                "review.invalid_proposal",
                "The proposed body must be a string.",
                status_code=422,
                details={"page_id": page.id, "field": "body"},
            )
        for key in ("tags", "concepts"):
            if key in proposal and (
                not isinstance(proposal[key], list)
                or not all(isinstance(item, str) for item in proposal[key])
            ):
                raise ReviewError(
                    "review.invalid_proposal",
                    f"The proposed {key} must be a list of strings.",
                    status_code=422,
                    details={"page_id": page.id, "field": key},
                )
        if "sources" in proposal and not isinstance(proposal["sources"], list):
            raise ReviewError(
                "review.invalid_proposal",
                "The proposed sources must be a list.",
                status_code=422,
                details={"page_id": page.id, "field": "sources"},
            )

        candidate = apply_proposal(page, proposal)
        try:
            ensure_valid_page(candidate)
        except WikiValidationError as exc:
            raise ReviewError(
                "review.invalid_proposal",
                "The proposed page is invalid.",
                status_code=422,
                details={"page_id": page.id, "errors": exc.errors},
            ) from exc

    async def _decide_short_answer_grade(
        self,
        session: AsyncSession,
        *,
        row: ReviewItem,
        decision: str,
        actor: str,
        now: datetime,
    ) -> bool:
        proposal = dict(row.proposed_content or {})
        attempt_id = self._uuid_or_none(proposal.get("attempt_id"))
        if attempt_id is None:
            raise ReviewError(
                "review.target_not_found",
                "The quiz attempt for this review item was not found.",
                status_code=404,
                details={"target_id": row.target_id},
            )
        attempt = await session.get(QuizAttempt, attempt_id)
        if attempt is None:
            raise ReviewError(
                "review.target_not_found",
                "The quiz attempt for this review item was not found.",
                status_code=404,
                details={"target_id": row.target_id},
            )
        quiz = await session.get(Quiz, attempt.quiz_id)
        if quiz is None:
            raise ReviewError(
                "review.target_not_found",
                "The quiz for this review item was not found.",
                status_code=404,
                details={"target_id": row.target_id},
            )

        item_id = str(proposal.get("item_id") or "")
        answers = [
            answer for answer in json_safe(attempt.answers or []) if isinstance(answer, dict)
        ]
        graded = next(
            (answer for answer in answers if str(answer.get("item_id")) == item_id),
            None,
        )
        if graded is None:
            raise ReviewError(
                "review.target_not_found",
                "The graded short answer for this review item was not found.",
                status_code=404,
                details={"target_id": row.target_id},
            )
        judge = graded.get("judge")
        if not isinstance(judge, dict):
            judge = {}
            graded["judge"] = judge
        judge["review_status"] = decision
        judge["reviewed_by"] = actor
        judge["reviewed_at"] = isoformat(now)
        judge["mastery_applied"] = False

        mastery_applied = False
        if decision == "approved":
            score = self._score_or_none(graded.get("score"))
            concept_ids = [
                str(value)
                for value in graded.get("concept_ids") or []
                if isinstance(value, str) and value.strip()
            ]
            if score is None or not concept_ids:
                raise ReviewError(
                    "review.invalid_proposal",
                    "The reviewed short answer has no usable score or concepts.",
                    status_code=422,
                    details={"target_id": row.target_id},
                )
            difficulty = graded.get("difficulty")
            await record_mastery_attempt(
                session,
                user_id=attempt.user_id,
                course=quiz.course,
                answers=[
                    GradedAnswer(
                        score=score,
                        difficulty=difficulty if isinstance(difficulty, str) else None,
                        concept_ids=tuple(dict.fromkeys(concept_ids)),
                    )
                ],
                submitted_at=attempt.submitted_at,
            )
            mastery_applied = True
            judge["mastery_applied"] = True

        attempt.answers = json_safe(answers)
        await session.flush()
        return mastery_applied

    @staticmethod
    def _uuid_or_none(value: object) -> uuid.UUID | None:
        if not isinstance(value, str):
            return None
        try:
            return uuid.UUID(value)
        except ValueError:
            return None

    @staticmethod
    def _score_or_none(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        score = float(value)
        if not 0.0 <= score <= 1.0:
            return None
        return score

    async def _evidence_status(
        self,
        session: AsyncSession,
        row: ReviewItem,
    ) -> dict[str, Any]:
        records: list[EvidenceRecord] = []
        page: WikiPageRecord | None = None
        if row.kind == "wiki_page":
            try:
                page = self.wiki.repository.find(row.target_id)
            except WikiNotFound:
                page = None
            proposal = dict(row.proposed_content or {})
            if "sources" in proposal:
                _collect_evidence(proposal["sources"], records)
            elif page is not None:
                _collect_evidence(page.sources, records)
        else:
            _collect_evidence(row.proposed_content or {}, records)

        resolver = EvidenceResolver(session, public_base_url=self.public_base_url)
        resolved = await resolver.resolve_many(records)
        official_external = sum(
            1
            for item in resolved
            if item.resolved
            and not item.issues
            and item.source is not None
            and item.source.kind in OFFICIAL_SOURCE_KINDS
            and may_leave_machine(item.source.sensitivity)
        )
        resolved_count = sum(1 for item in resolved if item.resolved)
        clean_count = sum(1 for item in resolved if item.resolved and not item.issues)
        broken_count = len(resolved) - resolved_count
        page_exam_critical = page is not None and page.frontmatter.get("exam_critical") is True
        generated_knowledge = page is not None and page.ai_generated and page.type in EVIDENCE_TYPES
        requires_official = row.tier == "exam-critical" or page_exam_critical
        required = requires_official or generated_knowledge
        satisfied = official_external > 0 if requires_official else clean_count > 0
        if not required or satisfied:
            block_reason = None
        elif not records:
            block_reason = "review.evidence.missing"
        elif resolved_count == 0:
            block_reason = "review.evidence.broken"
        elif not requires_official and clean_count == 0:
            block_reason = "review.evidence.invalid"
        else:
            block_reason = "review.evidence.not_official"

        return {
            "required": required,
            "satisfied": satisfied,
            "requires_official": requires_official,
            "official_external": official_external,
            "resolved": resolved_count,
            "clean": clean_count,
            "broken": broken_count,
            "total": len(records),
            "block_reason": block_reason,
            "block_message": (EVIDENCE_BLOCK_MESSAGES.get(block_reason) if block_reason else None),
            "sources": [
                {
                    "source_id": item.source_id,
                    "page": item.page,
                    "resolved": item.resolved,
                    "kind": item.source.kind if item.source is not None else None,
                    "title": item.source.title if item.source is not None else None,
                    "citation_anchor": item.citation_anchor,
                }
                for item in resolved
            ],
        }

    async def _summary(
        self,
        row: ReviewItem,
        snapshots: CitationSnapshotResolver,
    ) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "kind": row.kind,
            "target_id": row.target_id,
            "course": row.course,
            "tier": row.tier,
            "status": row.status,
            "title": row.title,
            "requester": row.requester,
            "assignee": row.assignee,
            "decision": row.decision,
            "decided_by": row.decided_by,
            "decided_at": _iso(row.decided_at),
            "reason": row.reason,
            "created_at": _iso(row.created_at),
            "updated_at": _iso(row.updated_at),
            "proposal": await self._proposal(row, snapshots),
        }

    async def _proposal(
        self,
        row: ReviewItem,
        snapshots: CitationSnapshotResolver,
    ) -> dict[str, Any]:
        proposal = json_safe(row.proposed_content or {})
        if not isinstance(proposal, dict):
            return {}
        if "citations" in proposal:
            proposal["citations"] = await snapshots.degrade(proposal["citations"])
        if "sources" in proposal:
            proposal["sources"] = await snapshots.degrade(proposal["sources"])
        criteria = proposal.get("criteria")
        if isinstance(criteria, list):
            for criterion in criteria:
                if isinstance(criterion, dict) and "citations" in criterion:
                    criterion["citations"] = await snapshots.degrade(criterion["citations"])
        return proposal

    async def _detail(self, session: AsyncSession, row: ReviewItem) -> dict[str, Any]:
        item = await self._summary(row, CitationSnapshotResolver(session))
        proposal = dict(item["proposal"])
        current: dict[str, Any] | None = None
        proposed: dict[str, Any] | None = None
        diff: list[dict[str, Any]] = []

        if row.kind == "wiki_page":
            try:
                page = self.wiki.repository.find(row.target_id)
            except WikiNotFound:
                page = None
            if page is not None:
                current = _page_content(page)
                proposed = _proposed_page_content(page, proposal)
                diff = _diff_lines(_content_text(current), _content_text(proposed))
        else:
            proposed = {"title": row.title, **proposal}
            diff = _diff_lines("", json.dumps(proposed, ensure_ascii=False, indent=2))

        item.update(
            {
                "current": current,
                "proposed": proposed,
                "diff": diff,
                "evidence": await self._evidence_status(session, row),
                "audit": await self._audit_entries(session, row),
            }
        )
        return item

    def _audit(
        self,
        session: AsyncSession,
        *,
        actor: str,
        action: str,
        row: ReviewItem,
        details: dict[str, Any],
    ) -> None:
        session.add(
            AuditLog(
                actor=actor,
                action=action,
                target_type="review_item",
                target_id=str(row.id),
                details=json_safe(details),
            )
        )

    async def _audit_entries(
        self,
        session: AsyncSession,
        row: ReviewItem,
    ) -> list[dict[str, Any]]:
        entries = list(
            await session.scalars(
                select(AuditLog)
                .where(
                    AuditLog.target_type == "review_item",
                    AuditLog.target_id == str(row.id),
                )
                .order_by(AuditLog.created_at, AuditLog.id)
            )
        )
        return [
            {
                "actor": entry.actor,
                "action": entry.action,
                "details": json_safe(entry.details or {}),
                "created_at": _iso(entry.created_at),
            }
            for entry in entries
        ]


__all__ = [
    "REVIEW_DECISIONS",
    "REVIEW_KINDS",
    "REVIEW_TIERS",
    "ReviewError",
    "ReviewService",
    "WikiError",
]
