"""Per-concept Beta mastery and progress views.

A concept starts at ``Beta(2, 2)``. Every graded quiz item contributes its
score to the posterior, weighted by item difficulty. When a concept has not
been practiced, its stored posterior decays toward the prior with a 30-day
half-life. Confidence is derived from the posterior variance, and the mastery
band is ``weak`` below 0.4, ``developing`` from 0.4 to 0.7, and ``strong``
above 0.7.

Prerequisite edges are read from approved wiki concept pages and displayed in
the progress views. They never propagate mastery: practicing one concept does
not change its dependants.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import (
    ConceptEdge,
    ConceptMastery,
    Quiz,
    QuizAttempt,
    WikiPage,
    utcnow,
)
from atlas.wiki import WikiError, isoformat

MASTERY_PRIOR_ALPHA = 2.0
MASTERY_PRIOR_BETA = 2.0
MASTERY_HALF_LIFE_DAYS = 30.0
MASTERY_WEAK_THRESHOLD = 0.4
MASTERY_STRONG_THRESHOLD = 0.7
DIFFICULTY_WEIGHTS = {
    "easy": 1.0,
    "medium": 1.5,
    "hard": 2.0,
}

MasteryBand = Literal["weak", "developing", "strong"]

_BAND_ORDER: dict[str, int] = {"weak": 0, "developing": 1, "strong": 2}


class ProgressError(WikiError):
    """Stable progress-domain error translated by the API layer."""


@dataclass(frozen=True)
class _Estimate:
    concept_id: str
    label: str
    course: str
    alpha: float
    beta: float
    mastery: float
    confidence: float
    band: MasteryBand
    last_evidence_at: datetime | None
    attempt_count: int


def posterior_mastery(alpha: float, beta: float) -> float:
    return alpha / (alpha + beta)


def posterior_variance(alpha: float, beta: float) -> float:
    total = alpha + beta
    return (alpha * beta) / (total * total * (total + 1.0))


def confidence_for(alpha: float, beta: float) -> float:
    """Return a 0-1 confidence for a Beta posterior.

    The prior has zero confidence. As evidence narrows the posterior variance,
    confidence approaches one.
    """

    variance = posterior_variance(alpha, beta)
    prior_variance = posterior_variance(MASTERY_PRIOR_ALPHA, MASTERY_PRIOR_BETA)
    return max(0.0, min(1.0, 1.0 - variance / prior_variance))


def band_for(mastery: float) -> MasteryBand:
    if mastery < MASTERY_WEAK_THRESHOLD:
        return "weak"
    if mastery > MASTERY_STRONG_THRESHOLD:
        return "strong"
    return "developing"


def decay_estimate(
    alpha: float,
    beta: float,
    *,
    last_evidence_at: datetime | None,
    now: datetime,
) -> tuple[float, float]:
    """Decay a posterior toward Beta(2, 2) with a 30-day half-life."""

    if last_evidence_at is None:
        return MASTERY_PRIOR_ALPHA, MASTERY_PRIOR_BETA
    elapsed_days = max(0.0, (now - last_evidence_at).total_seconds() / 86_400)
    factor = 0.5 ** (elapsed_days / MASTERY_HALF_LIFE_DAYS)
    return (
        MASTERY_PRIOR_ALPHA + (alpha - MASTERY_PRIOR_ALPHA) * factor,
        MASTERY_PRIOR_BETA + (beta - MASTERY_PRIOR_BETA) * factor,
    )


def _difficulty_weight(difficulty: object) -> float:
    return DIFFICULTY_WEIGHTS.get(str(difficulty), 1.0)


def _score(value: object) -> float:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int | float):
        return max(0.0, min(1.0, float(value)))
    return 0.0


def apply_score(
    alpha: float,
    beta: float,
    *,
    score: float,
    weight: float,
) -> tuple[float, float]:
    score = max(0.0, min(1.0, score))
    return alpha + weight * score, beta + weight * (1.0 - score)


async def record_attempt(
    session: AsyncSession,
    *,
    user_id: int,
    course: str,
    answers: list[dict[str, Any]],
    submitted_at: datetime,
) -> list[ConceptMastery]:
    """Apply one graded attempt to the user's concept posteriors.

    The caller owns the transaction, so the attempt and its mastery updates
    commit or roll back together.
    """

    observations: dict[str, list[tuple[float, float]]] = {}
    for answer in answers:
        concepts = answer.get("concept_ids")
        if not isinstance(concepts, list):
            continue
        weight = _difficulty_weight(answer.get("difficulty"))
        raw_score = answer.get("score")
        if raw_score is None:
            raw_score = answer.get("is_correct")
        score = _score(raw_score)
        for concept_id in dict.fromkeys(concepts):
            if not isinstance(concept_id, str) or not concept_id.strip():
                continue
            observations.setdefault(concept_id.strip(), []).append((score, weight))
    if not observations:
        return []

    rows = {
        row.concept_id: row
        for row in await session.scalars(
            select(ConceptMastery).where(
                ConceptMastery.user_id == user_id,
                ConceptMastery.concept_id.in_(observations),
            )
        )
    }
    updated: list[ConceptMastery] = []
    for concept_id, items in observations.items():
        row = rows.get(concept_id)
        if row is None:
            row = ConceptMastery(
                user_id=user_id,
                concept_id=concept_id,
                course=course,
                alpha=MASTERY_PRIOR_ALPHA,
                beta=MASTERY_PRIOR_BETA,
            )
            session.add(row)
            rows[concept_id] = row
        evidence_at = submitted_at
        if row.last_evidence_at is not None and row.last_evidence_at > evidence_at:
            evidence_at = row.last_evidence_at
        alpha, beta = decay_estimate(
            row.alpha,
            row.beta,
            last_evidence_at=row.last_evidence_at,
            now=evidence_at,
        )
        for score, weight in items:
            alpha, beta = apply_score(alpha, beta, score=score, weight=weight)
        row.alpha = alpha
        row.beta = beta
        row.course = course
        row.last_evidence_at = evidence_at
        updated.append(row)
    await session.flush()
    return updated


def _humanize(concept_id: str) -> str:
    slug = concept_id.rsplit(".", 1)[-1]
    return slug.replace("-", " ").replace("_", " ").strip().title() or concept_id


def _course_from_concept(concept_id: str) -> str:
    return concept_id.split(".", 1)[0] if "." in concept_id else ""


def _estimate(
    *,
    concept_id: str,
    label: str,
    course: str,
    alpha: float,
    beta: float,
    last_evidence_at: datetime | None,
    attempt_count: int,
    now: datetime,
) -> _Estimate:
    alpha, beta = decay_estimate(
        alpha,
        beta,
        last_evidence_at=last_evidence_at,
        now=now,
    )
    mastery = posterior_mastery(alpha, beta)
    return _Estimate(
        concept_id=concept_id,
        label=label,
        course=course,
        alpha=alpha,
        beta=beta,
        mastery=mastery,
        confidence=confidence_for(alpha, beta),
        band=band_for(mastery),
        last_evidence_at=last_evidence_at,
        attempt_count=attempt_count,
    )


def _estimate_dict(estimate: _Estimate) -> dict[str, Any]:
    return {
        "concept_id": estimate.concept_id,
        "label": estimate.label,
        "course": estimate.course,
        "alpha": estimate.alpha,
        "beta": estimate.beta,
        "mastery": estimate.mastery,
        "confidence": estimate.confidence,
        "band": estimate.band,
        "last_evidence_at": isoformat(estimate.last_evidence_at),
        "attempt_count": estimate.attempt_count,
    }


def _attempt_summary(
    attempt: QuizAttempt,
    *,
    course: str,
    title: str,
    bands: dict[str, MasteryBand],
) -> dict[str, Any]:
    concept_ids = [str(item) for item in attempt.concept_ids or []]
    attempt_bands = [bands[concept] for concept in concept_ids if concept in bands]
    band: MasteryBand | None = None
    for candidate in attempt_bands:
        if band is None or _BAND_ORDER[candidate] < _BAND_ORDER[band]:
            band = candidate
    return {
        "id": str(attempt.id),
        "quiz_id": str(attempt.quiz_id),
        "quiz_title": title,
        "course": course,
        "score": attempt.score,
        "correct_count": attempt.correct_count,
        "item_count": attempt.item_count,
        "duration_seconds": attempt.duration_seconds,
        "concept_ids": concept_ids,
        "band": band,
        "submitted_at": isoformat(attempt.submitted_at),
    }


class ProgressService:
    """Read the mastery heatmap, weak concepts, attempts, and next action."""

    async def overview(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        course: str | None = None,
        recent_limit: int = 10,
    ) -> dict[str, Any]:
        now = utcnow()
        mastery_rows = list(
            await session.scalars(select(ConceptMastery).where(ConceptMastery.user_id == user_id))
        )
        all_pages = list(
            await session.scalars(
                select(WikiPage).where(
                    WikiPage.type == "concept",
                    WikiPage.status == "approved",
                )
            )
        )
        labels = {page.id: page.title for page in all_pages}
        page_courses = {page.id: page.course for page in all_pages}
        all_rows = {row.concept_id: row for row in mastery_rows}

        attempt_rows = await self._attempt_rows(session, user_id=user_id, course=course)
        attempt_counts: dict[str, int] = {}
        for attempt, _quiz_course, _title in attempt_rows:
            for concept_id in attempt.concept_ids or []:
                attempt_counts[str(concept_id)] = attempt_counts.get(str(concept_id), 0) + 1

        concept_ids: set[str] = set()
        for page in all_pages:
            if course is None or page.course == course:
                concept_ids.add(page.id)
        for mastery_row in mastery_rows:
            if course is None or mastery_row.course == course:
                concept_ids.add(mastery_row.concept_id)

        estimates: dict[str, _Estimate] = {}
        for concept_id in concept_ids:
            row: ConceptMastery | None = all_rows.get(concept_id)
            estimates[concept_id] = _estimate(
                concept_id=concept_id,
                label=labels.get(concept_id) or _humanize(concept_id),
                course=(
                    row.course
                    if row is not None
                    else page_courses.get(concept_id) or _course_from_concept(concept_id)
                ),
                alpha=row.alpha if row is not None else MASTERY_PRIOR_ALPHA,
                beta=row.beta if row is not None else MASTERY_PRIOR_BETA,
                last_evidence_at=row.last_evidence_at if row is not None else None,
                attempt_count=attempt_counts.get(concept_id, 0),
                now=now,
            )

        edges = await self._edges_for(session, concept_ids=sorted(concept_ids))
        prerequisites: dict[str, list[dict[str, Any]]] = {}
        for edge in edges:
            prerequisite = await self._estimate_for_id(
                session,
                edge.prerequisite_id,
                rows=all_rows,
                labels=labels,
                page_courses=page_courses,
                attempt_counts=attempt_counts,
                now=now,
            )
            prerequisites.setdefault(edge.concept_id, []).append(_estimate_dict(prerequisite))

        concepts: list[dict[str, Any]] = []
        for estimate in sorted(
            estimates.values(),
            key=lambda item: (item.course, item.concept_id),
        ):
            item = _estimate_dict(estimate)
            item["prerequisites"] = prerequisites.get(estimate.concept_id, [])
            concepts.append(item)

        weak_concepts = sorted(
            [item for item in concepts if item["band"] == "weak"],
            key=lambda item: (item["mastery"], item["concept_id"]),
        )
        recent_attempts = [
            _attempt_summary(
                attempt,
                course=quiz_course,
                title=title,
                bands={concept_id: estimate.band for concept_id, estimate in estimates.items()},
            )
            for attempt, quiz_course, title in attempt_rows[:recent_limit]
        ]

        suggested: dict[str, Any] | None = None
        if concepts:
            chosen = min(
                concepts,
                key=lambda item: (
                    item["mastery"],
                    item["last_evidence_at"] is not None,
                    item["concept_id"],
                ),
            )
            suggested = {**chosen}
            if chosen["band"] == "weak":
                suggested["reason"] = "weak"
            elif chosen["last_evidence_at"] is None:
                suggested["reason"] = "unpracticed"
            elif chosen["band"] == "developing":
                suggested["reason"] = "developing"
            else:
                suggested["reason"] = "refresh"

        return {
            "course": course,
            "bands": {
                "weak": MASTERY_WEAK_THRESHOLD,
                "strong": MASTERY_STRONG_THRESHOLD,
            },
            "concepts": concepts,
            "weak_concepts": weak_concepts,
            "recent_attempts": recent_attempts,
            "suggested_next": suggested,
        }

    async def concept_detail(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        concept_id: str,
    ) -> dict[str, Any]:
        now = utcnow()
        row = await session.scalar(
            select(ConceptMastery).where(
                ConceptMastery.user_id == user_id,
                ConceptMastery.concept_id == concept_id,
            )
        )
        page = await session.get(WikiPage, concept_id)
        if row is None and (page is None or page.type != "concept"):
            raise ProgressError(
                "progress.concept_not_found",
                "The concept was not found.",
                status_code=404,
                details={"concept_id": concept_id},
            )

        labels = {page.id: page.title} if page is not None and page.type == "concept" else {}
        page_courses = {page.id: page.course} if page is not None and page.type == "concept" else {}
        all_rows = {concept_id: row} if row is not None else {}
        attempt_rows = await self._attempt_rows(
            session,
            user_id=user_id,
            course=row.course if row is not None else page.course if page is not None else None,
        )
        attempt_counts: dict[str, int] = {}
        supporting_rows: list[tuple[QuizAttempt, str, str]] = []
        for attempt, quiz_course, title in attempt_rows:
            for attempt_concept in attempt.concept_ids or []:
                key = str(attempt_concept)
                attempt_counts[key] = attempt_counts.get(key, 0) + 1
            if concept_id in (attempt.concept_ids or []):
                supporting_rows.append((attempt, quiz_course, title))

        estimate = await self._estimate_for_id(
            session,
            concept_id,
            rows=all_rows,
            labels=labels,
            page_courses=page_courses,
            attempt_counts=attempt_counts,
            now=now,
        )
        edges = list(
            await session.scalars(select(ConceptEdge).where(ConceptEdge.concept_id == concept_id))
        )
        reverse_edges = list(
            await session.scalars(
                select(ConceptEdge).where(ConceptEdge.prerequisite_id == concept_id)
            )
        )
        prerequisite_ids = list(dict.fromkeys(edge.prerequisite_id for edge in edges))
        dependent_ids = list(dict.fromkeys(edge.concept_id for edge in reverse_edges))
        related_ids = list(dict.fromkeys(prerequisite_ids + dependent_ids))
        if related_ids:
            related_rows = list(
                await session.scalars(
                    select(ConceptMastery).where(
                        ConceptMastery.user_id == user_id,
                        ConceptMastery.concept_id.in_(related_ids),
                    )
                )
            )
            for related_row in related_rows:
                all_rows.setdefault(related_row.concept_id, related_row)
        related_pages = list(
            await session.scalars(
                select(WikiPage).where(
                    WikiPage.id.in_(related_ids),
                    WikiPage.type == "concept",
                )
            )
        )
        for related in related_pages:
            labels.setdefault(related.id, related.title)
            page_courses.setdefault(related.id, related.course)

        prerequisite_estimates = [
            _estimate_dict(
                await self._estimate_for_id(
                    session,
                    prerequisite_id,
                    rows=all_rows,
                    labels=labels,
                    page_courses=page_courses,
                    attempt_counts=attempt_counts,
                    now=now,
                )
            )
            for prerequisite_id in prerequisite_ids
        ]
        dependent_estimates = [
            _estimate_dict(
                await self._estimate_for_id(
                    session,
                    dependent_id,
                    rows=all_rows,
                    labels=labels,
                    page_courses=page_courses,
                    attempt_counts=attempt_counts,
                    now=now,
                )
            )
            for dependent_id in dependent_ids
        ]

        supporting: list[dict[str, Any]] = []
        for attempt, quiz_course, title in supporting_rows:
            summary = _attempt_summary(
                attempt,
                course=quiz_course,
                title=title,
                bands={concept_id: estimate.band},
            )
            items = []
            for answer in attempt.answers or []:
                if concept_id not in (answer.get("concept_ids") or []):
                    continue
                items.append(
                    {
                        "item_id": answer.get("item_id"),
                        "prompt": answer.get("prompt"),
                        "difficulty": answer.get("difficulty"),
                        "is_correct": answer.get("is_correct"),
                        "score": answer.get("score"),
                        "concept_ids": answer.get("concept_ids") or [],
                    }
                )
            summary["items"] = items
            supporting.append(summary)

        detail = _estimate_dict(estimate)
        detail["prerequisites"] = prerequisite_estimates
        detail["prerequisite_of"] = dependent_estimates
        detail["supporting_attempts"] = supporting
        return detail

    async def attempts(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        course: str | None = None,
        concept_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        attempt_rows = await self._attempt_rows(
            session,
            user_id=user_id,
            course=course,
            concept_id=concept_id,
        )
        concept_ids = sorted(
            {
                str(item)
                for attempt, _course, _title in attempt_rows
                for item in attempt.concept_ids or []
            }
        )
        rows = (
            list(
                await session.scalars(
                    select(ConceptMastery).where(
                        ConceptMastery.user_id == user_id,
                        ConceptMastery.concept_id.in_(concept_ids),
                    )
                )
            )
            if concept_ids
            else []
        )
        now = utcnow()
        bands = {}
        for row in rows:
            alpha, beta = decay_estimate(
                row.alpha,
                row.beta,
                last_evidence_at=row.last_evidence_at,
                now=now,
            )
            bands[row.concept_id] = band_for(posterior_mastery(alpha, beta))
        return [
            _attempt_summary(attempt, course=quiz_course, title=title, bands=bands)
            for attempt, quiz_course, title in attempt_rows[:limit]
        ]

    async def _attempt_rows(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        course: str | None = None,
        concept_id: str | None = None,
    ) -> list[tuple[QuizAttempt, str, str]]:
        statement = (
            select(QuizAttempt, Quiz.course, Quiz.title)
            .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
            .where(QuizAttempt.user_id == user_id)
            .order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id)
        )
        if course is not None:
            statement = statement.where(Quiz.course == course)
        rows = list((await session.execute(statement)).all())
        if concept_id is None:
            return [(attempt, quiz_course, title) for attempt, quiz_course, title in rows]
        return [
            (attempt, quiz_course, title)
            for attempt, quiz_course, title in rows
            if concept_id in (attempt.concept_ids or [])
        ]

    async def _estimate_for_id(
        self,
        session: AsyncSession,
        concept_id: str,
        *,
        rows: dict[str, ConceptMastery],
        labels: dict[str, str],
        page_courses: dict[str, str],
        attempt_counts: dict[str, int],
        now: datetime,
    ) -> _Estimate:
        row = rows.get(concept_id)
        label = labels.get(concept_id)
        course = page_courses.get(concept_id)
        if row is not None:
            label = label or _humanize(concept_id)
            course = course or row.course
        elif label is None or course is None:
            page = await session.get(WikiPage, concept_id)
            if page is not None:
                label = label or page.title
                course = course or page.course
        return _estimate(
            concept_id=concept_id,
            label=label or _humanize(concept_id),
            course=course or _course_from_concept(concept_id),
            alpha=row.alpha if row is not None else MASTERY_PRIOR_ALPHA,
            beta=row.beta if row is not None else MASTERY_PRIOR_BETA,
            last_evidence_at=row.last_evidence_at if row is not None else None,
            attempt_count=attempt_counts.get(concept_id, 0),
            now=now,
        )

    async def _edges_for(
        self,
        session: AsyncSession,
        *,
        concept_ids: list[str],
    ) -> list[ConceptEdge]:
        if not concept_ids:
            return []
        return list(
            await session.scalars(
                select(ConceptEdge)
                .where(ConceptEdge.concept_id.in_(concept_ids))
                .order_by(ConceptEdge.prerequisite_id)
            )
        )
