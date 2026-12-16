"""Evidence-grounded quiz generation and validation.

The model receives a bounded set of approved wiki evidence records and returns
multiple-choice, numeric, or short-answer items that cite those records. Every
item is validated before it is stored: the schema, answer key, rubric,
citations, prompt uniqueness, and concept coverage must all hold. Invalid
output is retried at most twice. Valid practice items auto-approve with an
AI-generated badge; exam-critical items enter the human review queue.

Deterministic items are graded locally. Short answers are scored by a judge
model against the stored rubric. High-confidence grades update mastery; a
low-confidence grade stays provisional, enters the review queue, and does not
touch mastery until a human approves it.

A router or validation failure keeps the quiz draft, its request, and the raw
model attempts so the student can see what happened and retry.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.code_exercises import get_code_exercise, select_code_exercises
from atlas.config import Settings
from atlas.drafting import LANGUAGE_NAMES, resolve_request_language
from atlas.evidence import EvidenceRecord, EvidenceResolver, ResolvedEvidence
from atlas.language import LanguageSource, UserLanguage
from atlas.models import (
    AuditLog,
    ConceptMastery,
    Quiz,
    QuizAttempt,
    QuizItem,
    QuizProgress,
    WikiEvidence,
    WikiPage,
    utcnow,
)
from atlas.progress import (
    DIFFICULTY_WEIGHTS,
    MASTERY_PRIOR_ALPHA,
    MASTERY_PRIOR_BETA,
    GradedAnswer,
    apply_score,
    decay_estimate,
)
from atlas.progress import record_attempt as record_mastery_attempt
from atlas.review import ReviewService
from atlas.sandbox import SandboxClient, SandboxError
from atlas.sensitivity import may_leave_machine
from atlas.usage import record_response_usage_safely
from atlas.wiki import (
    OFFICIAL_SOURCE_KINDS,
    PAGE_ID_RE,
    WikiError,
    isoformat,
    json_safe,
    slugify,
)

logger = logging.getLogger("atlas.quizzes")

QuizMode = Literal["multiple_choice", "numeric", "short_answer", "code"]
QuizDifficulty = Literal["easy", "medium", "hard"]
QUIZ_MODES = ("multiple_choice", "numeric", "short_answer", "code")
QUIZ_DIFFICULTIES = ("easy", "medium", "hard")
QUIZ_MAX_ATTEMPTS = 3
QUIZ_SCHEMA_NAME = "atlas_quiz_generation"
SHORT_ANSWER = "short_answer"
CODE = "code"
JUDGE_SCHEMA_NAME = "atlas_short_answer_judge"
JUDGE_MAX_ATTEMPTS = 2
JUDGE_CONFIDENCE_THRESHOLD = 0.7
JUDGE_CORRECT_THRESHOLD = 0.5
QUIZ_SHORT_ANSWER_MAX = 6000
RUBRIC_MAX_CRITERIA = 8
QUIZ_ITEM_KEYS = {
    "prompt",
    "choices",
    "answer",
    "tolerance",
    "rationale",
    "difficulty",
    "concept_ids",
    "evidence_ids",
}
SHORT_ANSWER_ITEM_KEYS = QUIZ_ITEM_KEYS | {"rubric"}
QUIZ_CHOICE_KEYS = {"id", "text"}
RUBRIC_KEYS = {"id", "criterion", "description", "weight"}
QUIZ_TITLE_MAX = 300
QUIZ_PROMPT_MAX = 2000
QUIZ_MAX_CANDIDATE_PAGES = 50
QUIZ_ATTEMPT_MAX_DURATION_SECONDS = 7 * 24 * 60 * 60
MAX_EVIDENCE_PER_WIKI_PAGE = 2

# Language validation is deliberately conservative: generated items may keep
# source-language technical terms and quoted names, so only a clear majority of
# ordinary function words in the other language is treated as a mismatch.
GENERATED_ENGLISH_WORDS = {
    "a",
    "an",
    "and",
    "answer",
    "are",
    "as",
    "at",
    "be",
    "because",
    "by",
    "choose",
    "did",
    "do",
    "does",
    "following",
    "for",
    "from",
    "give",
    "has",
    "have",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "select",
    "statement",
    "that",
    "the",
    "these",
    "this",
    "those",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "why",
    "with",
    "would",
}
GENERATED_FRENCH_WORDS = {
    "au",
    "aux",
    "avec",
    "ce",
    "ces",
    "cette",
    "choix",
    "comment",
    "dans",
    "de",
    "des",
    "donne",
    "donnez",
    "du",
    "elle",
    "en",
    "est",
    "et",
    "explique",
    "expliquer",
    "fonction",
    "la",
    "le",
    "les",
    "par",
    "pas",
    "plus",
    "pour",
    "pourquoi",
    "que",
    "quel",
    "quelle",
    "quelles",
    "quels",
    "qui",
    "réponse",
    "selon",
    "sont",
    "suivant",
    "suivante",
    "sur",
    "un",
    "une",
    "valeur",
}

QUIZ_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "items"],
    "properties": {
        "title": {"type": "string"},
        "items": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "prompt",
                    "choices",
                    "answer",
                    "tolerance",
                    "rationale",
                    "difficulty",
                    "concept_ids",
                    "evidence_ids",
                ],
                "properties": {
                    "prompt": {"type": "string"},
                    "choices": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "text"],
                            "properties": {
                                "id": {"type": "string"},
                                "text": {"type": "string"},
                            },
                        },
                    },
                    "answer": {"type": "string"},
                    "tolerance": {"type": "number"},
                    "rationale": {"type": "string"},
                    "difficulty": {"type": "string", "enum": list(QUIZ_DIFFICULTIES)},
                    "concept_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                },
            },
        },
    },
}

SHORT_ANSWER_QUIZ_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "items"],
    "properties": {
        "title": {"type": "string"},
        "items": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "prompt",
                    "choices",
                    "answer",
                    "tolerance",
                    "rationale",
                    "difficulty",
                    "concept_ids",
                    "evidence_ids",
                    "rubric",
                ],
                "properties": {
                    "prompt": {"type": "string"},
                    "choices": {"type": "array", "maxItems": 0},
                    "answer": {"type": "string"},
                    "tolerance": {"type": "number"},
                    "rationale": {"type": "string"},
                    "difficulty": {"type": "string", "enum": list(QUIZ_DIFFICULTIES)},
                    "concept_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                    "rubric": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": RUBRIC_MAX_CRITERIA,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "criterion", "description", "weight"],
                            "properties": {
                                "id": {"type": "string"},
                                "criterion": {"type": "string"},
                                "description": {"type": "string"},
                                "weight": {"type": "number"},
                            },
                        },
                    },
                },
            },
        },
    },
}

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["criteria", "confidence", "feedback"],
    "properties": {
        "criteria": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["criterion_id", "points", "feedback", "evidence_ids"],
                "properties": {
                    "criterion_id": {"type": "string"},
                    "points": {"type": "number"},
                    "feedback": {"type": "string"},
                    "evidence_ids": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                },
            },
        },
        "confidence": {"type": "number"},
        "feedback": {"type": "string"},
    },
}

SYSTEM_PROMPT = (
    "You write ATLAS practice quiz items from approved course wiki pages and "
    "their evidence. Use only the supplied evidence. Every item must cite at "
    "least one evidence_id. Never invent facts, sources, page numbers, quotes, "
    "choices, or answer values. Cover every requested concept and use the exact "
    "concept_ids supplied. Write the quiz title, prompts, choices, rationales, "
    "reference answers, and rubric criteria in the requested language. Preserve "
    "source-language technical terms, names, acronyms, code identifiers, and "
    "quoted evidence exactly as they appear. Return only the strict JSON object "
    "requested by the schema."
)

JUDGE_SYSTEM_PROMPT = (
    "You are an ATLAS short-answer judge. Score the student's answer against "
    "every rubric criterion using only the supplied evidence. Return one result "
    "per criterion and cite at least one supplied evidence_id for each one. "
    "Never invent facts, sources, page numbers, or quotes. Write all feedback in "
    "the requested language. Preserve quoted evidence exactly in its original "
    "language. Confidence is your own certainty that the grade is correct, from "
    "zero to one. Return only the strict JSON object requested by the schema."
)


class QuizError(WikiError):
    """Stable quiz-domain error translated by the API layer."""


@dataclass(frozen=True)
class QuizEvidence:
    evidence_id: str
    wiki_page_id: str
    wiki_title: str
    resolved: ResolvedEvidence

    def as_prompt_dict(self) -> dict[str, Any]:
        source = self.resolved.source
        return {
            "evidence_id": self.evidence_id,
            "wiki_page_id": self.wiki_page_id,
            "wiki_title": self.wiki_title,
            "source_title": source.title if source is not None else "",
            "source_kind": source.kind if source is not None else "",
            "page": self.resolved.page,
            "quote": self.resolved.quote,
        }

    def as_citation(self) -> dict[str, Any]:
        return {
            "source_id": self.resolved.source_id,
            "page": self.resolved.page,
            "quote": self.resolved.quote,
            "bbox": self.resolved.bbox,
        }


@dataclass(frozen=True)
class ValidatedItem:
    prompt: str
    choices: list[dict[str, str]]
    answer_key: dict[str, Any]
    rationale: str
    difficulty: str
    concept_ids: list[str]
    evidence_ids: list[str]
    citations: list[dict[str, Any]]


@dataclass(frozen=True)
class GeneratedQuiz:
    quiz: dict[str, Any]
    review_items: list[dict[str, Any]]
    language: UserLanguage
    language_source: LanguageSource


@dataclass(frozen=True)
class SubmittedAnswer:
    """One answer the student submitted for a quiz item."""

    item_id: str
    choice_id: str | None = None
    value: str | None = None


class _QuizValidation(Exception):
    """Internal retry signal carrying the validation issues for feedback."""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues
        super().__init__("quiz validation failed")


def _issue(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "message": message, "details": details}


def _clean_text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    clean = " ".join(value.split())
    if not clean or len(clean) > limit:
        return None
    return clean


def _normalize_stem(value: str) -> str:
    return re.sub(r"[\W_]+", " ", value.casefold()).strip()


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _rubric_criterion(entry: object) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    criterion_id = _clean_text(entry.get("id"), 16)
    criterion = _clean_text(entry.get("criterion"), 300)
    description = _clean_text(entry.get("description"), 2000)
    weight = _finite_number(entry.get("weight"))
    if (
        criterion_id is None
        or criterion is None
        or description is None
        or weight is None
        or weight <= 0
    ):
        return None
    return {
        "id": criterion_id,
        "criterion": criterion,
        "description": description,
        "weight": weight,
    }


def _parse_numeric_answer(value: str) -> float | None:
    clean = value.strip()
    if not clean:
        return None
    # A comma always means a decimal separator here (French style, "3,14").
    # Thousands separators are unsupported: "1,000" is parsed as 1.0.
    if "," in clean and "." not in clean:
        clean = clean.replace(",", ".")
    try:
        parsed = float(clean)
    except ValueError:
        return None
    return _finite_number(parsed)


def _language_mismatch(text: str, expected: UserLanguage) -> UserLanguage | None:
    words = re.findall(r"[a-zà-ÿ]+", text.casefold())
    french = sum(1 for word in words if word in GENERATED_FRENCH_WORDS)
    english = sum(1 for word in words if word in GENERATED_ENGLISH_WORDS)
    if expected == "fr" and english >= 2 and english >= french + 2:
        return "en"
    if expected == "en" and french >= 2 and french >= english + 2:
        return "fr"
    return None


def _origin(evidence: list[QuizEvidence]) -> str:
    origins: set[str] = set()
    for item in evidence:
        source = item.resolved.source
        if source is None:
            continue
        if source.kind == "external":
            origins.add("external")
        elif source.kind == "notes":
            origins.add("student")
        elif source.kind in OFFICIAL_SOURCE_KINDS:
            origins.add("official")
        else:
            origins.add("mixed")
    if len(origins) > 1:
        return "mixed"
    return next(iter(origins), "ai")


class QuizService:
    """Generate, validate, persist, list, and read practice quizzes."""

    def __init__(
        self,
        settings: Settings,
        review: ReviewService,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
        sandbox_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.review = review
        self.http_transport = http_transport
        self.sandbox = SandboxClient(settings, transport=sandbox_transport)

    async def generate(
        self,
        session: AsyncSession,
        *,
        actor: str,
        course: str,
        concept_ids: list[str],
        mode: str = "multiple_choice",
        count: int = 5,
        difficulty: str | None = None,
        requested_language: UserLanguage | None,
        ui_language: UserLanguage,
        exam_critical: bool = False,
    ) -> GeneratedQuiz:
        if mode not in QUIZ_MODES:
            raise QuizError(
                "quiz.invalid_mode",
                "The quiz mode is not supported.",
                status_code=422,
                details={"mode": mode, "supported": list(QUIZ_MODES)},
            )
        if difficulty is not None and difficulty not in QUIZ_DIFFICULTIES:
            raise QuizError(
                "quiz.invalid_difficulty",
                "The quiz difficulty is not supported.",
                status_code=422,
                details={"difficulty": difficulty, "supported": list(QUIZ_DIFFICULTIES)},
            )

        concepts = self._normalize_concepts(course, concept_ids)
        # Concept ids are identifiers, not prose. Detecting from them would make
        # a French-UI request for "ada.concept.recursion" look like an English
        # request. Only bare labels such as "Récursion" carry a language hint.
        language_hint = " ".join(
            value
            for value in concept_ids
            if PAGE_ID_RE.fullmatch(" ".join(value.split()).strip().lower()) is None
        )
        language, language_source = resolve_request_language(
            language_hint,
            requested_language,
            ui_language,
        )
        requested_at = isoformat(utcnow())
        quiz = Quiz(
            course=course,
            title=f"{course.upper()} practice quiz",
            mode=mode,
            status="generating",
            tier="exam-critical" if exam_critical else "normal",
            difficulty=difficulty or "mixed",
            language=language,
            language_source=language_source,
            ai_generated=True,
            origin="official",
            concept_ids=concepts,
            created_by=actor,
            provenance=json_safe(
                {
                    "model": self.settings.chat_model,
                    "requested_at": requested_at,
                    "mode": mode,
                    "requested_count": count,
                    "requested_difficulty": difficulty,
                    "language": language,
                    "language_source": language_source,
                    "status": "generating",
                }
            ),
        )
        session.add(quiz)
        await session.commit()

        if mode == CODE:
            return await self._generate_code_quiz(
                session,
                quiz,
                actor=actor,
                course=course,
                concepts=concepts,
                count=count,
                difficulty=difficulty,
                language=language,
                language_source=language_source,
                exam_critical=exam_critical,
            )

        evidence = await self._retrieve_evidence(
            session,
            course,
            concepts,
            require_official=exam_critical,
        )
        if not evidence:
            error = QuizError(
                "quiz.evidence_unavailable",
                "No approved wiki evidence is available for that course concept set.",
                status_code=409,
                details={
                    "course": course,
                    "concept_ids": concepts,
                    "requires_official": exam_critical,
                },
            )
            await self._save_failure(
                session,
                quiz,
                actor=actor,
                code=error.code,
                message=error.message,
                attempts=0,
                validation_issues=[],
                raw_attempts=[],
            )
            error.details = {
                **error.details,
                "quiz_id": str(quiz.id),
                "draft_saved": True,
                "retryable": True,
            }
            raise error

        evidence_by_id = {f"E{index}": item for index, item in enumerate(evidence, start=1)}
        validation_issues: list[dict[str, Any]] = []
        raw_attempts: list[dict[str, Any]] = []
        for attempt in range(1, QUIZ_MAX_ATTEMPTS + 1):
            try:
                content = await self._generate(
                    session=session,
                    actor=actor,
                    course=course,
                    concepts=concepts,
                    mode=mode,
                    count=count,
                    difficulty=difficulty,
                    language=language,
                    evidence_by_id=evidence_by_id,
                    feedback=validation_issues if attempt > 1 else [],
                )
            except QuizError as exc:
                await self._save_failure(
                    session,
                    quiz,
                    actor=actor,
                    code=exc.code,
                    message=exc.message,
                    attempts=attempt,
                    validation_issues=validation_issues,
                    raw_attempts=raw_attempts,
                )
                exc.details = {
                    **exc.details,
                    "quiz_id": str(quiz.id),
                    "draft_saved": True,
                    "retryable": True,
                    "attempts": attempt,
                }
                raise

            raw_attempts.append({"attempt": attempt, "content": content})
            try:
                title, items = self._parse_and_validate(
                    content,
                    course=course,
                    evidence_by_id=evidence_by_id,
                    concepts=concepts,
                    mode=mode,
                    count=count,
                    language=language,
                )
            except _QuizValidation as exc:
                validation_issues = exc.issues
                logger.info(
                    "quiz validation rejected attempt=%s course=%s issues=%s",
                    attempt,
                    course,
                    [issue["code"] for issue in exc.issues],
                )
                continue

            return await self._persist_success(
                session,
                quiz,
                actor=actor,
                title=title,
                items=items,
                mode=mode,
                evidence_by_id=evidence_by_id,
                attempts=attempt,
                exam_critical=exam_critical,
                language=language,
                language_source=language_source,
            )

        error = QuizError(
            "quiz.validation_failed",
            "The model did not return a valid, grounded quiz after "
            f"{QUIZ_MAX_ATTEMPTS} attempts. The request and raw model output were saved.",
            status_code=422,
            details={
                "quiz_id": str(quiz.id),
                "draft_saved": True,
                "retryable": True,
                "attempts": QUIZ_MAX_ATTEMPTS,
                "validation_errors": validation_issues,
            },
        )
        await self._save_failure(
            session,
            quiz,
            actor=actor,
            code=error.code,
            message=error.message,
            attempts=QUIZ_MAX_ATTEMPTS,
            validation_issues=validation_issues,
            raw_attempts=raw_attempts,
        )
        raise error

    async def list_quizzes(
        self,
        session: AsyncSession,
        *,
        course: str | None = None,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        counts = (
            select(QuizItem.quiz_id, func.count(QuizItem.id).label("item_count"))
            .group_by(QuizItem.quiz_id)
            .subquery()
        )
        statement = (
            select(Quiz, func.coalesce(counts.c.item_count, 0))
            .outerjoin(counts, counts.c.quiz_id == Quiz.id)
            .order_by(Quiz.created_at.desc(), Quiz.id)
            .limit(limit)
        )
        if course is not None:
            statement = statement.where(Quiz.course == course)
        if status is not None:
            statement = statement.where(Quiz.status == status)
        rows = (await session.execute(statement)).all()
        return [self._summary(quiz, int(count)) for quiz, count in rows]

    async def _quiz_or_raise(
        self,
        session: AsyncSession,
        quiz_id: uuid.UUID,
    ) -> Quiz:
        quiz = await session.get(Quiz, quiz_id)
        if quiz is None:
            raise QuizError(
                "quiz.not_found",
                "The quiz was not found.",
                status_code=404,
                details={"quiz_id": str(quiz_id)},
            )
        return quiz

    async def get_quiz(
        self,
        session: AsyncSession,
        quiz_id: uuid.UUID,
        *,
        include_answers: bool | None = None,
    ) -> dict[str, Any]:
        quiz = await self._quiz_or_raise(session, quiz_id)
        reveal = quiz.status != "approved" if include_answers is None else include_answers
        return await self._detail(session, quiz, include_answers=reveal)

    async def _ready_items(
        self,
        session: AsyncSession,
        quiz: Quiz,
    ) -> list[QuizItem]:
        rows = list(
            await session.scalars(
                select(QuizItem)
                .where(QuizItem.quiz_id == quiz.id)
                .order_by(QuizItem.position, QuizItem.id)
            )
        )
        if quiz.status != "approved" or not rows or any(row.status != "approved" for row in rows):
            raise QuizError(
                "quiz.not_ready",
                "This quiz is not ready to take yet.",
                status_code=409,
                details={"quiz_id": str(quiz.id), "status": quiz.status},
            )
        return rows

    async def _progress_or_none(
        self,
        session: AsyncSession,
        *,
        quiz_id: uuid.UUID,
        user_id: int,
    ) -> QuizProgress | None:
        return await session.scalar(
            select(QuizProgress).where(
                QuizProgress.quiz_id == quiz_id,
                QuizProgress.user_id == user_id,
            )
        )

    @staticmethod
    def _progress_detail(progress: QuizProgress, quiz: Quiz) -> dict[str, Any]:
        return {
            "quiz_id": str(quiz.id),
            "course": quiz.course,
            "quiz_title": quiz.title,
            "current_item_id": progress.current_item_id,
            "answers": json_safe(progress.answers or []),
            "started_at": isoformat(progress.started_at),
            "updated_at": isoformat(progress.updated_at),
        }

    async def get_progress(
        self,
        session: AsyncSession,
        *,
        quiz_id: uuid.UUID,
        user_id: int,
    ) -> dict[str, Any]:
        quiz = await self._quiz_or_raise(session, quiz_id)
        await self._ready_items(session, quiz)
        progress = await self._progress_or_none(session, quiz_id=quiz.id, user_id=user_id)
        return {
            "quiz": await self._detail(session, quiz, include_answers=False),
            "progress": (self._progress_detail(progress, quiz) if progress is not None else None),
        }

    async def list_progress(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        course: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        statement = (
            select(QuizProgress)
            .join(Quiz, Quiz.id == QuizProgress.quiz_id)
            .where(
                QuizProgress.user_id == user_id,
                Quiz.status == "approved",
            )
            .order_by(QuizProgress.updated_at.desc(), QuizProgress.id)
            .limit(limit)
        )
        if course is not None:
            statement = statement.where(Quiz.course == course)
        rows = list(await session.scalars(statement))
        entries: list[dict[str, Any]] = []
        for progress in rows:
            quiz = await session.get(Quiz, progress.quiz_id)
            if quiz is None:
                continue
            try:
                await self._ready_items(session, quiz)
            except QuizError:
                continue
            entries.append(
                {
                    "progress": self._progress_detail(progress, quiz),
                    "quiz": await self._detail(session, quiz, include_answers=False),
                }
            )
        return entries

    async def save_progress(
        self,
        session: AsyncSession,
        *,
        quiz_id: uuid.UUID,
        user_id: int,
        current_item_id: str | None,
        answers: list[SubmittedAnswer],
    ) -> dict[str, Any]:
        quiz = await self._quiz_or_raise(session, quiz_id)
        rows = await self._ready_items(session, quiz)
        items_by_id = {str(row.id): row for row in rows}
        if current_item_id is not None and current_item_id not in items_by_id:
            raise QuizError(
                "quiz.progress_invalid_item",
                "The current item does not belong to this quiz.",
                status_code=422,
                details={"quiz_id": str(quiz.id), "item_id": current_item_id},
            )
        seen: set[str] = set()
        normalized: list[dict[str, Any]] = []
        for submitted in answers:
            if submitted.item_id not in items_by_id:
                raise QuizError(
                    "quiz.attempt_unknown_item",
                    "The attempt references an item that does not belong to this quiz.",
                    status_code=422,
                    details={"item_id": submitted.item_id},
                )
            if submitted.item_id in seen:
                raise QuizError(
                    "quiz.attempt_duplicate_item",
                    "The attempt contains more than one answer for the same item.",
                    status_code=422,
                    details={"item_id": submitted.item_id},
                )
            seen.add(submitted.item_id)
            self._validate_progress_answer(items_by_id[submitted.item_id], submitted)
            normalized.append(
                {
                    "item_id": submitted.item_id,
                    "choice_id": submitted.choice_id,
                    "value": submitted.value,
                }
            )
        progress = await self._progress_or_none(session, quiz_id=quiz.id, user_id=user_id)
        now = utcnow()
        if progress is None:
            progress = QuizProgress(
                quiz_id=quiz.id,
                user_id=user_id,
                started_at=now,
                updated_at=now,
            )
            session.add(progress)
        progress.current_item_id = current_item_id
        progress.answers = json_safe(normalized)
        progress.updated_at = now
        await session.commit()
        return {
            "quiz": await self._detail(session, quiz, include_answers=False),
            "progress": self._progress_detail(progress, quiz),
        }

    @staticmethod
    def _validate_progress_answer(item: QuizItem, submitted: SubmittedAnswer) -> None:
        if item.mode == "multiple_choice":
            if submitted.choice_id is None or submitted.value is not None:
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    "A multiple-choice answer must name exactly one choice.",
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            choices = {
                str(choice.get("id"))
                for choice in item.choices or []
                if isinstance(choice, dict) and choice.get("id") is not None
            }
            if submitted.choice_id not in choices:
                raise QuizError(
                    "quiz.attempt_invalid_choice",
                    "The submitted choice does not belong to this item.",
                    status_code=422,
                    details={"item_id": str(item.id), "choice_id": submitted.choice_id},
                )
            return
        if item.mode == "numeric":
            if submitted.value is None or submitted.choice_id is not None:
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    "A numeric answer must provide one numeric value.",
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            if _parse_numeric_answer(submitted.value) is None:
                raise QuizError(
                    "quiz.attempt_invalid_number",
                    "The submitted numeric answer is not a finite number.",
                    status_code=422,
                    details={"item_id": str(item.id)},
                )
            return
        if item.mode in {SHORT_ANSWER, CODE}:
            if submitted.value is None or submitted.choice_id is not None:
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    "This item requires exactly one written answer.",
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            if not submitted.value.strip():
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    (
                        "A code answer must not be empty."
                        if item.mode == CODE
                        else "A short answer must provide one written response."
                    ),
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            return
        raise QuizError(
            "quiz.attempt_invalid_answer",
            "This item type cannot be answered.",
            status_code=409,
            details={"item_id": str(item.id), "mode": item.mode},
        )

    async def submit_attempt(
        self,
        session: AsyncSession,
        *,
        quiz_id: uuid.UUID,
        user_id: int,
        actor: str,
        answers: list[SubmittedAnswer],
        duration_seconds: int,
    ) -> dict[str, Any]:
        quiz = await self._quiz_or_raise(session, quiz_id)
        rows = await self._ready_items(session, quiz)
        if duration_seconds < 0 or duration_seconds > QUIZ_ATTEMPT_MAX_DURATION_SECONDS:
            raise QuizError(
                "quiz.attempt_invalid_duration",
                "The attempt duration must be between zero and seven days.",
                status_code=422,
                details={
                    "duration_seconds": duration_seconds,
                    "max_duration_seconds": QUIZ_ATTEMPT_MAX_DURATION_SECONDS,
                },
            )

        items_by_id = {str(row.id): row for row in rows}
        seen: set[str] = set()
        for submitted in answers:
            if submitted.item_id not in items_by_id:
                raise QuizError(
                    "quiz.attempt_unknown_item",
                    "The attempt references an item that does not belong to this quiz.",
                    status_code=422,
                    details={"item_id": submitted.item_id},
                )
            if submitted.item_id in seen:
                raise QuizError(
                    "quiz.attempt_duplicate_item",
                    "The attempt contains more than one answer for the same item.",
                    status_code=422,
                    details={"item_id": submitted.item_id},
                )
            seen.add(submitted.item_id)

        missing = [str(row.id) for row in rows if str(row.id) not in seen]
        if missing:
            raise QuizError(
                "quiz.attempt_incomplete",
                "Answer every question before submitting the attempt.",
                status_code=422,
                details={"missing_item_ids": missing, "count": len(missing)},
            )

        submitted_by_id = {answer.item_id: answer for answer in answers}
        resolver = EvidenceResolver(session, public_base_url=self.settings.public_base_url)
        graded: list[dict[str, Any]] = []
        for row in rows:
            citations = await self._item_citations(row, resolver)
            graded.append(
                await self._grade_item(
                    session,
                    row,
                    submitted_by_id[str(row.id)],
                    actor=actor,
                    citations=citations,
                    language=cast(UserLanguage, quiz.language),
                )
            )

        attempt_id = uuid.uuid4()
        pending_review_count = 0
        for row, answer in zip(rows, graded, strict=True):
            judge = answer.get("judge")
            if not isinstance(judge, dict) or judge.get("review_status") != "pending":
                continue
            review = await self._queue_short_answer_review(
                session,
                actor=actor,
                quiz=quiz,
                attempt_id=attempt_id,
                user_id=user_id,
                item=row,
                graded=answer,
            )
            judge["review_item_id"] = review["id"]
            pending_review_count += 1

        correct_count = sum(1 for answer in graded if answer["is_correct"] is True)
        mastery_answers = [
            answer
            for answer in graded
            if not (
                isinstance(answer.get("judge"), dict)
                and answer["judge"].get("review_status") == "pending"
            )
        ]
        now = utcnow()
        await self._attach_mastery_deltas(
            session,
            user_id=user_id,
            graded=graded,
            submitted_at=now,
        )
        attempt = QuizAttempt(
            id=attempt_id,
            quiz_id=quiz.id,
            user_id=user_id,
            created_by=actor,
            course=quiz.course,
            quiz_title=quiz.title,
            tier=quiz.tier,
            difficulty=quiz.difficulty,
            quiz_provenance=json_safe(quiz.provenance or {}),
            mode=quiz.mode,
            score=sum(float(answer["score"]) for answer in graded) / len(rows),
            correct_count=correct_count,
            item_count=len(rows),
            duration_seconds=duration_seconds,
            answers=json_safe(graded),
            item_ids=[str(row.id) for row in rows],
            concept_ids=list(
                dict.fromkeys(
                    concept_id for answer in graded for concept_id in answer["concept_ids"]
                )
            ),
            ai_generated=quiz.ai_generated,
            origin=quiz.origin,
            submitted_at=now,
        )
        session.add(attempt)
        await record_mastery_attempt(
            session,
            user_id=user_id,
            course=quiz.course,
            answers=[
                GradedAnswer(
                    score=float(answer["score"]),
                    difficulty=answer.get("difficulty"),
                    concept_ids=tuple(answer["concept_ids"]),
                )
                for answer in mastery_answers
            ],
            submitted_at=now,
        )
        session.add(
            AuditLog(
                actor=actor,
                action="quiz.attempt",
                target_type="quiz",
                target_id=str(quiz.id),
                details=json_safe(
                    {
                        "course": quiz.course,
                        "attempt_id": str(attempt.id),
                        "score": attempt.score,
                        "correct_count": correct_count,
                        "item_count": len(rows),
                        "duration_seconds": duration_seconds,
                        "concept_ids": attempt.concept_ids,
                        "pending_review_count": pending_review_count,
                    }
                ),
            )
        )
        await session.execute(
            delete(QuizProgress).where(
                QuizProgress.quiz_id == quiz.id,
                QuizProgress.user_id == user_id,
            )
        )
        await session.commit()
        return self._attempt_detail(attempt)

    async def _attach_mastery_deltas(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        graded: list[dict[str, Any]],
        submitted_at: datetime,
    ) -> None:
        eligible = [
            answer
            for answer in graded
            if not (
                isinstance(answer.get("judge"), dict)
                and answer["judge"].get("review_status") == "pending"
            )
        ]
        concept_ids = sorted(
            {
                str(concept_id).strip()
                for answer in eligible
                for concept_id in answer.get("concept_ids") or []
                if str(concept_id).strip()
            }
        )
        stored = (
            {
                row.concept_id: row
                for row in await session.scalars(
                    select(ConceptMastery).where(
                        ConceptMastery.user_id == user_id,
                        ConceptMastery.concept_id.in_(concept_ids),
                    )
                )
            }
            if concept_ids
            else {}
        )
        state: dict[str, tuple[float, float]] = {}
        for concept_id in concept_ids:
            row = stored.get(concept_id)
            if row is None:
                state[concept_id] = (MASTERY_PRIOR_ALPHA, MASTERY_PRIOR_BETA)
            else:
                evidence_at = submitted_at
                if row.last_evidence_at is not None and row.last_evidence_at > evidence_at:
                    evidence_at = row.last_evidence_at
                state[concept_id] = decay_estimate(
                    row.alpha,
                    row.beta,
                    last_evidence_at=row.last_evidence_at,
                    now=evidence_at,
                )
        for answer in graded:
            deltas: list[dict[str, Any]] = []
            judge = answer.get("judge")
            pending = isinstance(judge, dict) and judge.get("review_status") == "pending"
            if not pending:
                score = max(0.0, min(1.0, float(answer.get("score", 0.0))))
                weight = DIFFICULTY_WEIGHTS.get(str(answer.get("difficulty")), 1.0)
                for concept_id in dict.fromkeys(
                    str(concept_id).strip()
                    for concept_id in answer.get("concept_ids") or []
                    if str(concept_id).strip()
                ):
                    alpha, beta = state.get(concept_id, (MASTERY_PRIOR_ALPHA, MASTERY_PRIOR_BETA))
                    before = alpha / (alpha + beta)
                    alpha, beta = apply_score(
                        alpha,
                        beta,
                        score=score,
                        weight=weight,
                    )
                    after = alpha / (alpha + beta)
                    state[concept_id] = (alpha, beta)
                    deltas.append(
                        {
                            "concept_id": concept_id,
                            "before": before,
                            "after": after,
                            "delta": after - before,
                        }
                    )
            answer["mastery_delta"] = deltas

    async def list_attempts(
        self,
        session: AsyncSession,
        *,
        quiz_id: uuid.UUID,
        user_id: int,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        quiz = await self._quiz_or_raise(session, quiz_id)
        rows = list(
            await session.scalars(
                select(QuizAttempt)
                .where(
                    QuizAttempt.quiz_id == quiz.id,
                    QuizAttempt.user_id == user_id,
                )
                .order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id)
                .limit(limit)
            )
        )
        return [self._attempt_detail(row) for row in rows]

    async def get_attempt(
        self,
        session: AsyncSession,
        *,
        attempt_id: uuid.UUID,
        user_id: int,
    ) -> dict[str, Any]:
        attempt = await session.scalar(
            select(QuizAttempt).where(
                QuizAttempt.id == attempt_id,
                QuizAttempt.user_id == user_id,
            )
        )
        if attempt is None:
            raise QuizError(
                "quiz.attempt_not_found",
                "The quiz attempt was not found.",
                status_code=404,
                details={"attempt_id": str(attempt_id)},
            )
        return self._attempt_detail(attempt)

    async def list_attempt_history(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        course: str | None = None,
        quiz_id: uuid.UUID | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        statement = (
            select(QuizAttempt)
            .where(QuizAttempt.user_id == user_id)
            .order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id)
            .limit(limit)
        )
        if course is not None:
            statement = statement.where(QuizAttempt.course == course)
        if quiz_id is not None:
            statement = statement.where(QuizAttempt.quiz_id == quiz_id)
        rows = list(await session.scalars(statement))
        return [self._attempt_detail(row) for row in rows]

    async def _grade_item(
        self,
        session: AsyncSession,
        item: QuizItem,
        submitted: SubmittedAnswer,
        *,
        actor: str,
        citations: list[dict[str, Any]],
        language: UserLanguage,
    ) -> dict[str, Any]:
        response: dict[str, Any]
        answer_key: dict[str, Any]
        if item.mode == "multiple_choice":
            if submitted.choice_id is None or submitted.value is not None:
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    "A multiple-choice answer must name exactly one choice.",
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            choices = {
                str(choice.get("id")): str(choice.get("text") or "")
                for choice in item.choices or []
                if isinstance(choice, dict) and choice.get("id") is not None
            }
            if submitted.choice_id not in choices:
                raise QuizError(
                    "quiz.attempt_invalid_choice",
                    "The submitted choice does not belong to this item.",
                    status_code=422,
                    details={"item_id": str(item.id), "choice_id": submitted.choice_id},
                )
            expected = (
                item.answer_key.get("choice_id") if isinstance(item.answer_key, dict) else None
            )
            response = {
                "choice_id": submitted.choice_id,
                "choice_text": choices[submitted.choice_id],
            }
            answer_key = {
                "choice_id": expected,
                "choice_text": choices.get(str(expected), ""),
            }
            is_correct = submitted.choice_id == expected
        elif item.mode == "numeric":
            if submitted.value is None or submitted.choice_id is not None:
                raise QuizError(
                    "quiz.attempt_invalid_answer",
                    "A numeric answer must provide one numeric value.",
                    status_code=422,
                    details={"item_id": str(item.id), "mode": item.mode},
                )
            value = _parse_numeric_answer(submitted.value)
            if value is None:
                raise QuizError(
                    "quiz.attempt_invalid_number",
                    "The submitted numeric answer is not a finite number.",
                    status_code=422,
                    details={"item_id": str(item.id)},
                )
            key = item.answer_key if isinstance(item.answer_key, dict) else {}
            expected = _finite_number(key.get("value"))
            tolerance = _finite_number(key.get("tolerance", 0))
            if expected is None or tolerance is None or tolerance < 0:
                raise QuizError(
                    "quiz.attempt_unusable_answer_key",
                    "This item has no usable numeric answer key.",
                    status_code=409,
                    details={"item_id": str(item.id)},
                )
            response = {"value": value, "raw": submitted.value.strip()}
            answer_key = {"value": expected, "tolerance": tolerance}
            is_correct = abs(value - expected) <= tolerance
        elif item.mode == SHORT_ANSWER:
            return await self._grade_short_answer(
                session,
                item,
                submitted,
                actor=actor,
                citations=citations,
                language=language,
            )
        elif item.mode == CODE:
            return await self._grade_code(item, submitted, citations=citations)
        else:
            raise QuizError(
                "quiz.attempt_invalid_answer",
                "This item type cannot be graded deterministically.",
                status_code=409,
                details={"item_id": str(item.id), "mode": item.mode},
            )

        return {
            "item_id": str(item.id),
            "position": item.position,
            "mode": item.mode,
            "prompt": item.prompt,
            "difficulty": item.difficulty,
            "concept_ids": list(item.concept_ids or []),
            "response": response,
            "answer_key": answer_key,
            "is_correct": is_correct,
            "score": 1.0 if is_correct else 0.0,
            "rationale": item.rationale,
            "citations": citations,
        }

    async def _grade_code(
        self,
        item: QuizItem,
        submitted: SubmittedAnswer,
        *,
        citations: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if submitted.value is None or submitted.choice_id is not None:
            raise QuizError(
                "quiz.attempt_invalid_answer",
                "A code answer must provide exactly one source submission.",
                status_code=422,
                details={"item_id": str(item.id), "mode": item.mode},
            )
        code = submitted.value
        if not code.strip():
            raise QuizError(
                "quiz.attempt_invalid_answer",
                "A code answer must not be empty.",
                status_code=422,
                details={"item_id": str(item.id), "mode": item.mode},
            )
        if len(code.encode("utf-8")) > self.settings.sandbox_max_code_bytes:
            raise QuizError(
                "quiz.attempt_code_too_long",
                "The code submission is too large for the sandbox.",
                status_code=422,
                details={
                    "item_id": str(item.id),
                    "max_bytes": self.settings.sandbox_max_code_bytes,
                },
            )

        key = item.answer_key if isinstance(item.answer_key, dict) else {}
        exercise_id = key.get("exercise_id")
        if not isinstance(exercise_id, str) or not exercise_id.strip():
            raise QuizError(
                "quiz.attempt_unusable_code_answer_key",
                "This code item has no registered exercise.",
                status_code=409,
                details={"item_id": str(item.id)},
            )
        exercise = get_code_exercise(exercise_id)
        if exercise is None:
            raise QuizError(
                "quiz.exercise_unavailable",
                "This code exercise is no longer registered in the sandbox.",
                status_code=409,
                details={"item_id": str(item.id), "exercise_id": exercise_id},
            )

        try:
            result = await self.sandbox.run(exercise_id=exercise.id, code=code)
        except SandboxError as exc:
            raise QuizError(
                exc.code,
                exc.message,
                status_code=exc.status_code,
            ) from exc

        return {
            "item_id": str(item.id),
            "position": item.position,
            "mode": item.mode,
            "prompt": item.prompt,
            "difficulty": item.difficulty,
            "concept_ids": list(item.concept_ids or []),
            "response": {"value": code},
            "answer_key": {
                "exercise_id": exercise.id,
                "function_name": exercise.function_name,
            },
            "is_correct": result.passed,
            "score": 1.0 if result.passed else 0.0,
            "rationale": item.rationale,
            "citations": citations,
            "sandbox": result.as_dict(),
        }

    async def _grade_short_answer(
        self,
        session: AsyncSession,
        item: QuizItem,
        submitted: SubmittedAnswer,
        *,
        actor: str,
        citations: list[dict[str, Any]],
        language: UserLanguage,
    ) -> dict[str, Any]:
        if submitted.value is None or submitted.choice_id is not None:
            raise QuizError(
                "quiz.attempt_invalid_answer",
                "A short answer must provide one written response.",
                status_code=422,
                details={"item_id": str(item.id), "mode": item.mode},
            )
        answer = submitted.value.strip()
        if not answer:
            raise QuizError(
                "quiz.attempt_invalid_answer",
                "A short answer must provide one written response.",
                status_code=422,
                details={"item_id": str(item.id), "mode": item.mode},
            )
        if len(answer) > QUIZ_SHORT_ANSWER_MAX:
            raise QuizError(
                "quiz.attempt_answer_too_long",
                "The short answer is too long.",
                status_code=422,
                details={
                    "item_id": str(item.id),
                    "max_length": QUIZ_SHORT_ANSWER_MAX,
                    "length": len(answer),
                },
            )

        key = item.answer_key if isinstance(item.answer_key, dict) else {}
        rubric = self._stored_rubric(key)
        reference_answer = key.get("reference_answer")
        if (
            not rubric
            or not isinstance(reference_answer, str)
            or not reference_answer.strip()
            or not citations
        ):
            raise QuizError(
                "quiz.attempt_unusable_answer_key",
                "This short-answer item has no usable rubric, reference answer, or evidence.",
                status_code=409,
                details={"item_id": str(item.id)},
            )

        judged = await self._judge_answer(
            session,
            item,
            actor=actor,
            answer=answer,
            reference_answer=reference_answer.strip(),
            rubric=rubric,
            citations=citations,
            language=language,
        )
        score = sum(
            float(criterion["points"]) * float(criterion["weight"])
            for criterion in judged["criteria"]
        ) / sum(float(criterion["weight"]) for criterion in judged["criteria"])
        confidence = float(judged["confidence"])
        high_confidence = confidence >= JUDGE_CONFIDENCE_THRESHOLD

        return {
            "item_id": str(item.id),
            "position": item.position,
            "mode": item.mode,
            "prompt": item.prompt,
            "difficulty": item.difficulty,
            "concept_ids": list(item.concept_ids or []),
            "response": {"value": answer},
            "answer_key": {
                "reference_answer": reference_answer.strip(),
                "rubric": rubric,
            },
            "is_correct": score >= JUDGE_CORRECT_THRESHOLD,
            "score": score,
            "rationale": item.rationale,
            "citations": citations,
            "judge": {
                "model": self.settings.chat_model,
                "language": language,
                "score": score,
                "confidence": confidence,
                "threshold": JUDGE_CONFIDENCE_THRESHOLD,
                "high_confidence": high_confidence,
                "feedback": judged["feedback"],
                "criteria": judged["criteria"],
                "review_status": "not_required" if high_confidence else "pending",
            },
        }

    async def _judge_answer(
        self,
        session: AsyncSession,
        item: QuizItem,
        *,
        actor: str,
        answer: str,
        reference_answer: str,
        rubric: list[dict[str, Any]],
        citations: list[dict[str, Any]],
        language: UserLanguage,
    ) -> dict[str, Any]:
        evidence_by_id = {
            f"E{index}": citation for index, citation in enumerate(citations, start=1)
        }
        validation_issues: list[dict[str, Any]] = []
        for attempt in range(1, JUDGE_MAX_ATTEMPTS + 1):
            content = await self._call_judge(
                session,
                item,
                actor=actor,
                answer=answer,
                reference_answer=reference_answer,
                rubric=rubric,
                evidence_by_id=evidence_by_id,
                language=language,
                feedback=validation_issues if attempt > 1 else [],
            )
            try:
                return self._parse_judge(
                    content,
                    rubric=rubric,
                    evidence_by_id=evidence_by_id,
                    language=language,
                )
            except _QuizValidation as exc:
                validation_issues = exc.issues
                logger.info(
                    "short-answer judge rejected attempt=%s item=%s issues=%s",
                    attempt,
                    item.id,
                    [issue["code"] for issue in exc.issues],
                )
        raise QuizError(
            "quiz.judge_invalid_response",
            f"The judge did not return a valid rubric score after {JUDGE_MAX_ATTEMPTS} attempts.",
            status_code=502,
            details={
                "attempts": JUDGE_MAX_ATTEMPTS,
                "validation_errors": validation_issues,
            },
        )

    async def _call_judge(
        self,
        session: AsyncSession,
        item: QuizItem,
        *,
        actor: str,
        answer: str,
        reference_answer: str,
        rubric: list[dict[str, Any]],
        evidence_by_id: dict[str, dict[str, Any]],
        language: UserLanguage,
        feedback: list[dict[str, Any]],
    ) -> str:
        evidence = []
        for evidence_id, citation in evidence_by_id.items():
            source = citation.get("source") if isinstance(citation, dict) else None
            evidence.append(
                {
                    "evidence_id": evidence_id,
                    "source_title": (source.get("title") if isinstance(source, dict) else "") or "",
                    "source_kind": (source.get("kind") if isinstance(source, dict) else "") or "",
                    "page": citation.get("page"),
                    "quote": citation.get("quote") or "",
                }
            )
        user_payload = {
            "prompt": item.prompt,
            "rubric": rubric,
            "reference_answer": reference_answer,
            "student_answer": answer,
            "language": language,
            "language_name": LANGUAGE_NAMES[language],
            "evidence": evidence,
        }
        instruction = (
            "Grade the student answer against every rubric criterion. Return one "
            "criteria entry for every rubric id, with points from zero to one and "
            "short criterion-level feedback. Every criterion must cite at least one "
            f"supplied evidence_id. Write every feedback string in "
            f"{LANGUAGE_NAMES[language]}. Keep quoted evidence in its original "
            "language. Confidence is your certainty that this grade is correct."
        )
        if feedback:
            instruction += (
                " Your previous output was rejected by validation: "
                + "; ".join(f"{issue.get('code')} {issue.get('details', {})}" for issue in feedback)
                + ". Fix every issue and return complete strict JSON."
            )
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": instruction
                    + "\n\n"
                    + json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": JUDGE_SCHEMA_NAME,
                    "strict": True,
                    "schema": JUDGE_SCHEMA,
                },
            },
            "temperature": 0,
            "max_tokens": 2048,
        }
        headers: dict[str, str] = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.quiz_generation_timeout_seconds,
                transport=self.http_transport,
            ) as client:
                response = await client.post(
                    f"{self.settings.router_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise QuizError(
                "quiz.judge_timeout",
                "9Router did not answer the short-answer judge within "
                f"{self.settings.quiz_generation_timeout_seconds:g} s. Retry when the "
                "router is responsive.",
                status_code=502,
                details={"timeout_seconds": self.settings.quiz_generation_timeout_seconds},
            ) from exc
        except httpx.HTTPError as exc:
            raise QuizError(
                "quiz.judge_unreachable",
                f"9Router is unreachable at {self.settings.router_url}.",
                status_code=502,
                details={"router_url": self.settings.router_url},
            ) from exc

        if response.status_code in {401, 403}:
            raise QuizError(
                "quiz.judge_auth_failed",
                f"9Router rejected the API key (HTTP {response.status_code}). Check "
                "ATLAS_ROUTER_API_KEY, then recreate the study service.",
                status_code=502,
                details={"http_status": response.status_code},
            )
        if response.status_code >= 400:
            raise QuizError(
                "quiz.judge_error",
                f"The short-answer judge call failed (HTTP {response.status_code}).",
                status_code=502,
                details={
                    "http_status": response.status_code,
                    "technical_detail": self._error_detail(response),
                },
            )
        try:
            body = response.json()
        except ValueError:
            return ""
        await record_response_usage_safely(
            session,
            body=body,
            actor=actor,
            task="quiz.judge",
            fallback_model=self.settings.chat_model,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices:
            return ""
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        return content if isinstance(content, str) else ""

    def _parse_judge(
        self,
        content: str,
        *,
        rubric: list[dict[str, Any]],
        evidence_by_id: dict[str, dict[str, Any]],
        language: UserLanguage,
    ) -> dict[str, Any]:
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise _QuizValidation(
                [
                    _issue(
                        "quiz.judge.invalid_json",
                        "The judge response was not valid JSON.",
                        error=str(exc),
                    )
                ]
            ) from exc
        if not isinstance(parsed, dict):
            raise _QuizValidation(
                [
                    _issue(
                        "quiz.judge.invalid_schema",
                        "The judge response was not a JSON object.",
                    )
                ]
            )
        issues: list[dict[str, Any]] = []
        expected_keys = {"criteria", "confidence", "feedback"}
        if set(parsed) != expected_keys:
            issues.append(
                _issue(
                    "quiz.judge.invalid_schema",
                    "The judge response does not match the required schema.",
                    missing=sorted(expected_keys - set(parsed)),
                    extra=sorted(set(parsed) - expected_keys),
                )
            )
        confidence = _finite_number(parsed.get("confidence"))
        if confidence is None or confidence < 0 or confidence > 1:
            issues.append(
                _issue(
                    "quiz.judge.invalid_schema",
                    "The judge confidence must be a number between zero and one.",
                    field="confidence",
                )
            )
        overall_feedback = _clean_text(parsed.get("feedback"), 4000)
        if overall_feedback is None:
            issues.append(
                _issue(
                    "quiz.judge.invalid_schema",
                    "The judge response has no usable overall feedback.",
                    field="feedback",
                )
            )
        raw_criteria = parsed.get("criteria")
        if not isinstance(raw_criteria, list):
            issues.append(
                _issue(
                    "quiz.judge.invalid_schema",
                    "The judge criteria must be an array.",
                    field="criteria",
                )
            )
            raw_criteria = []
        expected_ids = [str(criterion["id"]) for criterion in rubric]
        by_id: dict[str, dict[str, Any]] = {}
        for index, entry in enumerate(raw_criteria):
            if not isinstance(entry, dict) or set(entry) != {
                "criterion_id",
                "points",
                "feedback",
                "evidence_ids",
            }:
                issues.append(
                    _issue(
                        "quiz.judge.invalid_schema",
                        "A judge criterion does not match the required schema.",
                        criterion=index,
                    )
                )
                continue
            criterion_id = _clean_text(entry.get("criterion_id"), 16)
            if criterion_id is None or criterion_id not in expected_ids:
                issues.append(
                    _issue(
                        "quiz.judge.unknown_criterion",
                        "The judge returned a criterion outside the rubric.",
                        criterion=index,
                        criterion_id=criterion_id,
                    )
                )
                continue
            if criterion_id in by_id:
                issues.append(
                    _issue(
                        "quiz.judge.duplicate_criterion",
                        "The judge returned a rubric criterion more than once.",
                        criterion_id=criterion_id,
                    )
                )
                continue
            points = _finite_number(entry.get("points"))
            if points is None or points < 0 or points > 1:
                issues.append(
                    _issue(
                        "quiz.judge.invalid_schema",
                        "Judge points must be a number between zero and one.",
                        criterion_id=criterion_id,
                    )
                )
                points = 0.0
            criterion_feedback = _clean_text(entry.get("feedback"), 2000)
            if criterion_feedback is None:
                issues.append(
                    _issue(
                        "quiz.judge.invalid_schema",
                        "A judge criterion has no usable feedback.",
                        criterion_id=criterion_id,
                    )
                )
            raw_evidence = entry.get("evidence_ids")
            if (
                not isinstance(raw_evidence, list)
                or not raw_evidence
                or not all(isinstance(value, str) for value in raw_evidence)
            ):
                issues.append(
                    _issue(
                        "quiz.judge.missing_citation",
                        "A judge criterion did not cite any evidence.",
                        criterion_id=criterion_id,
                    )
                )
                cited_ids: list[str] = []
            else:
                cited_ids = list(
                    dict.fromkeys(value.strip() for value in raw_evidence if value.strip())
                )
                unknown = [value for value in cited_ids if value not in evidence_by_id]
                if unknown:
                    issues.append(
                        _issue(
                            "quiz.judge.unknown_citation",
                            "A judge criterion cited evidence outside the supplied set.",
                            criterion_id=criterion_id,
                            evidence_ids=unknown,
                        )
                    )
                cited_ids = [value for value in cited_ids if value in evidence_by_id]
                if not cited_ids:
                    issues.append(
                        _issue(
                            "quiz.judge.missing_citation",
                            "A judge criterion did not cite usable evidence.",
                            criterion_id=criterion_id,
                        )
                    )
            by_id[criterion_id] = {
                "criterion_id": criterion_id,
                "points": points,
                "feedback": criterion_feedback or "",
                "evidence_ids": cited_ids,
                "citations": [evidence_by_id[value] for value in cited_ids],
            }
        missing = [criterion_id for criterion_id in expected_ids if criterion_id not in by_id]
        if missing:
            issues.append(
                _issue(
                    "quiz.judge.missing_criterion",
                    "The judge did not score every rubric criterion.",
                    criterion_ids=missing,
                )
            )
        if len(raw_criteria) != len(expected_ids):
            issues.append(
                _issue(
                    "quiz.judge.invalid_schema",
                    "The judge returned the wrong number of criteria.",
                    expected=len(expected_ids),
                    returned=len(raw_criteria),
                )
            )
        feedback_text = " ".join(
            [
                overall_feedback or "",
                *(
                    str(entry.get("feedback") or "")
                    for entry in raw_criteria
                    if isinstance(entry, dict)
                ),
            ]
        )
        detected = _language_mismatch(feedback_text, language)
        if detected is not None:
            issues.append(
                _issue(
                    "quiz.judge.language_mismatch",
                    "The judge feedback does not use the requested language.",
                    expected=language,
                    detected=detected,
                )
            )
        if issues:
            raise _QuizValidation(issues)
        assert confidence is not None
        assert overall_feedback is not None
        criteria = []
        for criterion in rubric:
            scored = by_id[str(criterion["id"])]
            criteria.append(
                {
                    **scored,
                    "criterion": criterion["criterion"],
                    "description": criterion["description"],
                    "weight": float(criterion["weight"]),
                }
            )
        return {
            "confidence": float(confidence),
            "feedback": overall_feedback,
            "criteria": criteria,
        }

    @staticmethod
    def _stored_rubric(answer_key: dict[str, Any]) -> list[dict[str, Any]]:
        rubric: list[dict[str, Any]] = []
        raw = answer_key.get("rubric")
        if not isinstance(raw, list):
            return rubric
        for entry in raw:
            criterion = _rubric_criterion(entry)
            if criterion is not None:
                rubric.append(criterion)
        return rubric

    async def _queue_short_answer_review(
        self,
        session: AsyncSession,
        *,
        actor: str,
        quiz: Quiz,
        attempt_id: uuid.UUID,
        user_id: int,
        item: QuizItem,
        graded: dict[str, Any],
    ) -> dict[str, Any]:
        judge = graded["judge"]
        title = f"{quiz.title} — Q{item.position} short answer"
        return await self.review.submit(
            session,
            actor=actor,
            kind="short_answer_grade",
            target_id=f"{attempt_id}:{item.id}",
            tier="exam-critical" if quiz.tier == "exam-critical" else "normal",
            title=title[:QUIZ_TITLE_MAX],
            course=quiz.course,
            reason=("The judge was not confident enough to update mastery automatically."),
            proposal={
                "course": quiz.course,
                "quiz_id": str(quiz.id),
                "quiz_title": quiz.title,
                "attempt_id": str(attempt_id),
                "item_id": str(item.id),
                "position": item.position,
                "prompt": item.prompt,
                "answer": graded["response"].get("value"),
                "reference_answer": graded["answer_key"].get("reference_answer"),
                "rubric": graded["answer_key"].get("rubric") or [],
                "difficulty": item.difficulty,
                "concept_ids": list(item.concept_ids or []),
                "user_id": user_id,
                "language": judge.get("language"),
                "model": judge.get("model"),
                "score": graded["score"],
                "confidence": judge.get("confidence"),
                "threshold": judge.get("threshold"),
                "feedback": judge.get("feedback"),
                "criteria": judge.get("criteria") or [],
                "citations": graded.get("citations") or [],
            },
            commit=False,
        )

    async def _item_citations(
        self,
        row: QuizItem,
        resolver: EvidenceResolver,
    ) -> list[dict[str, Any]]:
        records = [
            EvidenceRecord(
                source_id=str(citation.get("source_id") or ""),
                page=citation.get("page") if isinstance(citation.get("page"), int) else None,
                quote=str(citation.get("quote") or ""),
                bbox=[
                    float(value)
                    for value in citation.get("bbox") or []
                    if isinstance(value, int | float) and not isinstance(value, bool)
                ],
            )
            for citation in row.citations or []
            if isinstance(citation, dict)
        ]
        resolved = await resolver.resolve_many(records)
        return [json_safe(evidence.as_dict()) for evidence in resolved]

    def _attempt_detail(self, attempt: QuizAttempt) -> dict[str, Any]:
        return {
            "id": str(attempt.id),
            "quiz_id": str(attempt.quiz_id) if attempt.quiz_id is not None else None,
            "course": attempt.course,
            "quiz_title": attempt.quiz_title,
            "mode": attempt.mode,
            "score": attempt.score,
            "correct_count": attempt.correct_count,
            "item_count": attempt.item_count,
            "duration_seconds": attempt.duration_seconds,
            "item_ids": list(attempt.item_ids or []),
            "concept_ids": list(attempt.concept_ids or []),
            "answers": json_safe(attempt.answers or []),
            "ai_generated": attempt.ai_generated,
            "origin": attempt.origin,
            "tier": attempt.tier,
            "difficulty": attempt.difficulty,
            "quiz_provenance": json_safe(attempt.quiz_provenance or {}),
            "created_by": attempt.created_by,
            "submitted_at": isoformat(attempt.submitted_at),
            "created_at": isoformat(attempt.created_at),
        }

    async def _persist_success(
        self,
        session: AsyncSession,
        quiz: Quiz,
        *,
        actor: str,
        title: str,
        items: list[ValidatedItem],
        mode: str,
        evidence_by_id: dict[str, QuizEvidence],
        attempts: int,
        exam_critical: bool,
        language: UserLanguage,
        language_source: LanguageSource,
    ) -> GeneratedQuiz:
        used_ids = list(
            dict.fromkeys(evidence_id for item in items for evidence_id in item.evidence_ids)
        )
        used = [evidence_by_id[evidence_id] for evidence_id in used_ids]
        status = "pending_review" if exam_critical else "approved"
        now = utcnow()
        quiz.title = title
        quiz.status = status
        quiz.origin = _origin(used)
        quiz.error = None
        quiz.updated_at = now
        quiz.provenance = json_safe(
            {
                **dict(quiz.provenance or {}),
                "status": status,
                "generated_at": isoformat(now),
                "attempts": attempts,
                "evidence_count": len(used),
                "citation_count": sum(len(item.citations) for item in items),
                "used_evidence_ids": used_ids,
                "wiki_page_ids": list(dict.fromkeys(item.wiki_page_id for item in used)),
                "model": self.settings.chat_model,
                "language": language,
                "language_source": language_source,
            }
        )

        rows: list[QuizItem] = []
        for position, item in enumerate(items, start=1):
            row = QuizItem(
                quiz_id=quiz.id,
                position=position,
                mode=mode,
                prompt=item.prompt,
                choices=item.choices,
                answer_key=item.answer_key,
                rationale=item.rationale,
                difficulty=item.difficulty,
                concept_ids=item.concept_ids,
                citations=item.citations,
                status=status,
                ai_generated=True,
            )
            session.add(row)
            rows.append(row)
        await session.flush()

        review_items: list[dict[str, Any]] = []
        if exam_critical:
            for row, item in zip(rows, items, strict=True):
                resolved_citations = [
                    evidence_by_id[evidence_id].resolved.as_dict()
                    for evidence_id in item.evidence_ids
                ]
                review_items.append(
                    await self.review.submit(
                        session,
                        actor=actor,
                        kind="quiz_item",
                        target_id=str(row.id),
                        tier="exam-critical",
                        title=f"{title} — {row.position}"[:QUIZ_TITLE_MAX],
                        course=quiz.course,
                        reason=(
                            "Exam-critical generated quiz item requires human review "
                            "before it can be used."
                        ),
                        proposal={
                            "quiz_id": str(quiz.id),
                            "prompt": row.prompt,
                            "choices": row.choices,
                            "answer_key": row.answer_key,
                            "rationale": row.rationale,
                            "difficulty": row.difficulty,
                            "concept_ids": row.concept_ids,
                            "citations": resolved_citations,
                        },
                    )
                )

        session.add(
            AuditLog(
                actor=actor,
                action="quiz.generate",
                target_type="quiz",
                target_id=str(quiz.id),
                details=json_safe(
                    {
                        "course": quiz.course,
                        "mode": mode,
                        "status": status,
                        "tier": quiz.tier,
                        "attempts": attempts,
                        "evidence_count": len(used),
                        "review_items": len(review_items),
                    }
                ),
            )
        )
        await session.commit()
        detail = await self._detail(session, quiz, include_answers=True)
        return GeneratedQuiz(
            quiz=detail,
            review_items=review_items,
            language=language,
            language_source=language_source,
        )

    async def _generate_code_quiz(
        self,
        session: AsyncSession,
        quiz: Quiz,
        *,
        actor: str,
        course: str,
        concepts: list[str],
        count: int,
        difficulty: str | None,
        language: UserLanguage,
        language_source: LanguageSource,
        exam_critical: bool,
    ) -> GeneratedQuiz:
        exercises = select_code_exercises(
            course=course,
            concept_ids=concepts,
            limit=count,
            difficulty=difficulty,
        )
        if not exercises:
            error = QuizError(
                "quiz.code_exercises_unavailable",
                "No registered code exercise is available for that course.",
                status_code=409,
                details={"course": course, "concept_ids": concepts},
            )
            await self._save_failure(
                session,
                quiz,
                actor=actor,
                code=error.code,
                message=error.message,
                attempts=0,
                validation_issues=[],
                raw_attempts=[],
            )
            error.details = {
                **error.details,
                "quiz_id": str(quiz.id),
                "draft_saved": True,
                "retryable": True,
            }
            raise error

        status = "pending_review" if exam_critical else "approved"
        now = utcnow()
        # The fallback selection can return exercises that do not match every
        # requested concept. Advertise only concepts the chosen items exercise.
        covered = [
            concept
            for concept in concepts
            if any(concept in exercise.concept_ids for exercise in exercises)
        ]
        quiz.concept_ids = covered or list(
            dict.fromkeys(
                concept_id for exercise in exercises for concept_id in exercise.concept_ids
            )
        )
        exercise_difficulties = {exercise.difficulty for exercise in exercises}
        quiz.difficulty = (
            next(iter(exercise_difficulties)) if len(exercise_difficulties) == 1 else "mixed"
        )
        title = (
            f"{course.upper()} — exercices de code"
            if language == "fr"
            else f"{course.upper()} code practice"
        )
        quiz.title = title
        quiz.status = status
        quiz.ai_generated = False
        quiz.origin = "official"
        quiz.error = None
        quiz.updated_at = now
        quiz.provenance = json_safe(
            {
                **dict(quiz.provenance or {}),
                "model": None,
                "status": status,
                "generated_at": isoformat(now),
                "attempts": 0,
                "evidence_count": 0,
                "citation_count": 0,
                "exercise_ids": [exercise.id for exercise in exercises],
                "language": language,
                "language_source": language_source,
            }
        )

        rows: list[QuizItem] = []
        for position, exercise in enumerate(exercises, start=1):
            row = QuizItem(
                quiz_id=quiz.id,
                position=position,
                mode=CODE,
                prompt=exercise.prompt_fr if language == "fr" else exercise.prompt,
                choices=[],
                answer_key={
                    "exercise_id": exercise.id,
                    "function_name": exercise.function_name,
                    "starter_code": exercise.starter_code,
                },
                rationale=exercise.rationale_fr if language == "fr" else exercise.rationale,
                difficulty=exercise.difficulty,
                concept_ids=list(exercise.concept_ids),
                citations=[],
                status=status,
                ai_generated=False,
            )
            session.add(row)
            rows.append(row)
        await session.flush()

        review_items: list[dict[str, Any]] = []
        if exam_critical:
            for row in rows:
                review_items.append(
                    await self.review.submit(
                        session,
                        actor=actor,
                        kind="quiz_item",
                        target_id=str(row.id),
                        tier="exam-critical",
                        title=f"{title} — {row.position}"[:QUIZ_TITLE_MAX],
                        course=quiz.course,
                        reason=(
                            "Exam-critical code exercise requires human review "
                            "before it can be used."
                        ),
                        proposal={
                            "quiz_id": str(quiz.id),
                            "prompt": row.prompt,
                            "choices": [],
                            "answer_key": row.answer_key,
                            "rationale": row.rationale,
                            "difficulty": row.difficulty,
                            "concept_ids": row.concept_ids,
                            "citations": [],
                        },
                    )
                )

        session.add(
            AuditLog(
                actor=actor,
                action="quiz.generate",
                target_type="quiz",
                target_id=str(quiz.id),
                details=json_safe(
                    {
                        "course": quiz.course,
                        "mode": CODE,
                        "status": status,
                        "tier": quiz.tier,
                        "attempts": 0,
                        "evidence_count": 0,
                        "exercise_ids": [exercise.id for exercise in exercises],
                        "review_items": len(review_items),
                    }
                ),
            )
        )
        await session.commit()
        detail = await self._detail(session, quiz, include_answers=True)
        return GeneratedQuiz(
            quiz=detail,
            review_items=review_items,
            language=language,
            language_source=language_source,
        )

    async def _save_failure(
        self,
        session: AsyncSession,
        quiz: Quiz,
        *,
        actor: str,
        code: str,
        message: str,
        attempts: int,
        validation_issues: list[dict[str, Any]],
        raw_attempts: list[dict[str, Any]],
    ) -> None:
        now = utcnow()
        quiz.status = "failed"
        quiz.updated_at = now
        quiz.error = json_safe(
            {
                "code": code,
                "message": message,
                "attempts": attempts,
                "validation_errors": validation_issues,
                "raw_attempts": raw_attempts,
                "failed_at": isoformat(now),
            }
        )
        quiz.provenance = json_safe(
            {
                **dict(quiz.provenance or {}),
                "status": "failed",
                "failed_at": isoformat(now),
                "attempts": attempts,
                "error_code": code,
            }
        )
        session.add(
            AuditLog(
                actor=actor,
                action="quiz.generate",
                target_type="quiz",
                target_id=str(quiz.id),
                details=json_safe(
                    {
                        "course": quiz.course,
                        "status": "failed",
                        "error_code": code,
                        "attempts": attempts,
                    }
                ),
            )
        )
        await session.commit()

    def _normalize_concepts(self, course: str, concept_ids: list[str]) -> list[str]:
        normalized: list[str] = []
        for raw in concept_ids:
            term = " ".join(str(raw).split()).strip()
            if not term:
                continue
            canonical = term.lower()
            match = PAGE_ID_RE.fullmatch(canonical)
            if match is not None:
                if match.group("course") != course:
                    raise QuizError(
                        "quiz.invalid_concept_course",
                        "Every concept must belong to the requested course.",
                        status_code=422,
                        details={"course": course, "concept_id": term},
                    )
                normalized.append(canonical)
            else:
                normalized.append(f"{course}.concept.{slugify(term)}")
        if not normalized:
            raise QuizError(
                "quiz.concepts_required",
                "At least one concept is required to generate a quiz.",
                status_code=422,
            )
        return list(dict.fromkeys(normalized))

    async def _retrieve_evidence(
        self,
        session: AsyncSession,
        course: str,
        concepts: list[str],
        *,
        require_official: bool,
    ) -> list[QuizEvidence]:
        pages = list(
            await session.scalars(
                select(WikiPage)
                .where(
                    WikiPage.course == course,
                    WikiPage.status == "approved",
                )
                .order_by(WikiPage.updated_at.desc(), WikiPage.id)
                .limit(QUIZ_MAX_CANDIDATE_PAGES)
            )
        )
        concept_set = set(concepts)
        terms = {concept.rsplit(".", 1)[-1].replace("-", " ").casefold() for concept in concepts}

        def relevance(page: WikiPage) -> int:
            page_concepts = {str(item) for item in (page.frontmatter or {}).get("concepts") or []}
            if page.id in concept_set:
                return 3
            if page_concepts & concept_set:
                return 2
            text = f"{page.title} {page.body}".casefold()
            if any(term and term in text for term in terms):
                return 1
            return 0

        ordered = sorted(
            pages,
            key=lambda page: (-relevance(page), -page.updated_at.timestamp(), page.id),
        )
        resolver = EvidenceResolver(session, public_base_url=self.settings.public_base_url)
        evidence: list[QuizEvidence] = []
        seen: set[tuple[str, int | None, str]] = set()
        for page in ordered:
            rows = list(
                await session.scalars(
                    select(WikiEvidence)
                    .where(WikiEvidence.page_id == page.id)
                    .order_by(WikiEvidence.position)
                )
            )
            accepted = 0
            for row in rows:
                item = await resolver.resolve(
                    EvidenceRecord(
                        source_id=row.source_ref,
                        page=row.page_number,
                        quote=row.quote,
                        bbox=[float(value) for value in row.bbox],
                    )
                )
                if (
                    not item.resolved
                    or item.issues
                    or item.page is None
                    or item.source is None
                    or not item.quote.strip()
                    or item.source.status != "ready"
                    or not may_leave_machine(item.source.sensitivity)
                    or (require_official and item.source.kind not in OFFICIAL_SOURCE_KINDS)
                ):
                    continue
                key = (item.source_id, item.page, " ".join(item.quote.split()))
                if key in seen:
                    continue
                seen.add(key)
                evidence.append(
                    QuizEvidence(
                        evidence_id=f"E{len(evidence) + 1}",
                        wiki_page_id=page.id,
                        wiki_title=page.title,
                        resolved=item,
                    )
                )
                accepted += 1
                if (
                    len(evidence) >= self.settings.quiz_max_evidence
                    or accepted >= MAX_EVIDENCE_PER_WIKI_PAGE
                ):
                    break
            if len(evidence) >= self.settings.quiz_max_evidence:
                break
        return evidence

    async def _generate(
        self,
        *,
        session: AsyncSession,
        actor: str,
        course: str,
        concepts: list[str],
        mode: str,
        count: int,
        difficulty: str | None,
        language: UserLanguage,
        evidence_by_id: dict[str, QuizEvidence],
        feedback: list[dict[str, Any]],
    ) -> str:
        shape = (
            "multiple-choice items, each with two to four choices whose ids are "
            "stable labels such as A, B, C. Set answer to the correct choice id. "
            "Keep choices non-empty."
            if mode == "multiple_choice"
            else (
                "numeric items. Set choices to an empty array, answer to the exact "
                "numeric value as a decimal string, and tolerance to the accepted "
                "absolute error (zero or greater)."
                if mode == "numeric"
                else "short-answer items. Set choices to an empty array and tolerance to "
                "zero. Set answer to a complete reference answer that a strong student "
                "would give. Fill rubric with two to five criteria; every criterion "
                "has a stable id such as C1, a short criterion label, a description "
                "of what a correct answer must show, and a positive weight."
            )
        )
        user_payload: dict[str, Any] = {
            "course": course,
            "concept_ids": concepts,
            "mode": mode,
            "count": count,
            "difficulty": difficulty or "mixed",
            "language": language,
            "language_name": LANGUAGE_NAMES[language],
            "evidence": [item.as_prompt_dict() for item in evidence_by_id.values()],
        }
        instruction = (
            "Write up to "
            f"{count} practice quiz items for this course concept set. Return {shape} "
            f"Write the title, prompts, choices, and rationales in "
            f"{LANGUAGE_NAMES[language]}. Each item must cover at least one requested "
            "concept and cite at least one evidence_id. Keep quoted evidence and "
            "technical terms in their original language."
        )
        if feedback:
            instruction += (
                " Your previous output was rejected by validation: "
                + "; ".join(f"{issue.get('code')} {issue.get('details', {})}" for issue in feedback)
                + ". Fix every issue and return complete strict JSON."
            )
        payload = {
            "model": self.settings.chat_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": instruction
                    + "\n\n"
                    + json.dumps(user_payload, ensure_ascii=False, sort_keys=True),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": QUIZ_SCHEMA_NAME,
                    "strict": True,
                    "schema": (SHORT_ANSWER_QUIZ_SCHEMA if mode == SHORT_ANSWER else QUIZ_SCHEMA),
                },
            },
            "temperature": 0.2,
            "max_tokens": 4096,
        }
        headers: dict[str, str] = {}
        if self.settings.router_api_key is not None:
            headers["Authorization"] = f"Bearer {self.settings.router_api_key.get_secret_value()}"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.quiz_generation_timeout_seconds,
                transport=self.http_transport,
            ) as client:
                response = await client.post(
                    f"{self.settings.router_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
        except httpx.TimeoutException as exc:
            raise QuizError(
                "quiz.router_timeout",
                "9Router did not answer the quiz request within "
                f"{self.settings.quiz_generation_timeout_seconds:g} s. The quiz request "
                "was saved; retry when the router is responsive.",
                status_code=502,
                details={"timeout_seconds": self.settings.quiz_generation_timeout_seconds},
            ) from exc
        except httpx.HTTPError as exc:
            raise QuizError(
                "quiz.router_unreachable",
                f"9Router is unreachable at {self.settings.router_url}. The quiz request "
                "was saved; retry when the router is available.",
                status_code=502,
                details={"router_url": self.settings.router_url},
            ) from exc

        if response.status_code in {401, 403}:
            raise QuizError(
                "quiz.router_auth_failed",
                f"9Router rejected the API key (HTTP {response.status_code}). Check "
                "ATLAS_ROUTER_API_KEY, then recreate the study service.",
                status_code=502,
                details={"http_status": response.status_code},
            )
        if response.status_code >= 400:
            raise QuizError(
                "quiz.router_error",
                f"The quiz generation call failed (HTTP {response.status_code}). The quiz "
                "request was saved; retry when the router is healthy.",
                status_code=502,
                details={
                    "http_status": response.status_code,
                    "technical_detail": self._error_detail(response),
                },
            )

        try:
            body = response.json()
        except ValueError:
            return ""
        await record_response_usage_safely(
            session,
            body=body,
            actor=actor,
            task="quiz.generate",
            fallback_model=self.settings.chat_model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            details={"mode": mode, "count": count},
        )
        choices = body.get("choices") if isinstance(body, dict) else None
        if not isinstance(choices, list) or not choices:
            return ""
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        return content if isinstance(content, str) else ""

    def _parse_and_validate(
        self,
        content: str,
        *,
        course: str,
        evidence_by_id: dict[str, QuizEvidence],
        concepts: list[str],
        mode: str,
        count: int,
        language: UserLanguage,
    ) -> tuple[str, list[ValidatedItem]]:
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise _QuizValidation(
                [
                    _issue(
                        "quiz.validation.invalid_json",
                        "The model response was not valid JSON.",
                        error=str(exc),
                    )
                ]
            ) from exc
        if not isinstance(parsed, dict):
            raise _QuizValidation(
                [
                    _issue(
                        "quiz.validation.invalid_schema",
                        "The model response was not a JSON object.",
                    )
                ]
            )

        issues: list[dict[str, Any]] = []
        unknown_top = sorted(set(parsed) - {"title", "items"})
        if unknown_top:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "The quiz response contains unsupported fields.",
                    fields=unknown_top,
                )
            )
        title = _clean_text(parsed.get("title"), QUIZ_TITLE_MAX)
        if title is None:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "The quiz title must be a non-empty string.",
                    field="title",
                )
            )
            title = "Practice quiz"

        raw_items = parsed.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise _QuizValidation(
                [
                    *issues,
                    _issue(
                        "quiz.validation.invalid_schema",
                        "The quiz must contain at least one item.",
                        field="items",
                    ),
                ]
            )
        if len(raw_items) > count:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "The model returned more items than requested.",
                    requested=count,
                    returned=len(raw_items),
                )
            )

        validated: list[ValidatedItem] = []
        item_keys = SHORT_ANSWER_ITEM_KEYS if mode == SHORT_ANSWER else QUIZ_ITEM_KEYS
        for index, raw in enumerate(raw_items):
            item_issues = len(issues)
            if not isinstance(raw, dict):
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz item was not an object.",
                        item=index,
                    )
                )
                continue

            missing_keys = sorted(item_keys - set(raw))
            extra_keys = sorted(set(raw) - item_keys)
            if missing_keys or extra_keys:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz item does not match the required schema.",
                        item=index,
                        missing=missing_keys,
                        extra=extra_keys,
                    )
                )
            if mode == SHORT_ANSWER and "rubric" not in raw:
                issues.append(
                    _issue(
                        "quiz.validation.missing_rubric",
                        "A short-answer item did not provide a rubric.",
                        item=index,
                        field="rubric",
                    )
                )

            prompt = _clean_text(raw.get("prompt"), QUIZ_PROMPT_MAX)
            if prompt is None:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz item has no usable prompt.",
                        item=index,
                        field="prompt",
                    )
                )

            choices, choice_ids = self._validate_choices(
                raw.get("choices"),
                mode=mode,
                item=index,
                issues=issues,
            )
            answer_key = self._validate_answer(
                raw,
                mode=mode,
                choice_ids=choice_ids,
                item=index,
                issues=issues,
            )
            rubric = (
                self._validate_rubric(raw.get("rubric"), item=index, issues=issues)
                if mode == SHORT_ANSWER
                else []
            )
            if answer_key is not None and mode == SHORT_ANSWER:
                answer_key = {**answer_key, "rubric": rubric}
            rationale = _clean_text(raw.get("rationale"), 4000)
            if rationale is None:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz item has no usable rationale.",
                        item=index,
                        field="rationale",
                    )
                )
            difficulty = raw.get("difficulty")
            if difficulty not in QUIZ_DIFFICULTIES:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz item has an unsupported difficulty.",
                        item=index,
                        field="difficulty",
                    )
                )

            item_concepts = self._validate_concepts(
                raw.get("concept_ids"),
                course=course,
                requested=concepts,
                item=index,
                issues=issues,
            )
            evidence_ids, citations = self._validate_citations(
                raw.get("evidence_ids"),
                evidence_by_id=evidence_by_id,
                item=index,
                issues=issues,
            )

            if len(issues) > item_issues or prompt is None or rationale is None:
                continue
            if answer_key is None or difficulty not in QUIZ_DIFFICULTIES:
                continue
            validated.append(
                ValidatedItem(
                    prompt=prompt,
                    choices=choices,
                    answer_key=answer_key,
                    rationale=rationale,
                    difficulty=str(difficulty),
                    concept_ids=item_concepts,
                    evidence_ids=evidence_ids,
                    citations=citations,
                )
            )

        normalized_stems: dict[str, int] = {}
        for index, item in enumerate(validated):
            stem = _normalize_stem(item.prompt)
            if stem in normalized_stems:
                issues.append(
                    _issue(
                        "quiz.validation.duplicate_stem",
                        "Two generated items use the same prompt.",
                        item=index,
                        duplicate_of=normalized_stems[stem],
                    )
                )
            else:
                normalized_stems[stem] = index

        covered = {concept for item in validated for concept in item.concept_ids}
        missing = [concept for concept in concepts if concept not in covered]
        if missing:
            issues.append(
                _issue(
                    "quiz.validation.uncovered_concept",
                    "The generated items do not cover every requested concept.",
                    concept_ids=missing,
                )
            )

        generated_parts: list[str] = [title]
        for item in validated:
            generated_parts.extend(
                [item.prompt, *(choice["text"] for choice in item.choices), item.rationale]
            )
            reference_answer = item.answer_key.get("reference_answer")
            if isinstance(reference_answer, str):
                generated_parts.append(reference_answer)
            for criterion in item.answer_key.get("rubric") or []:
                if not isinstance(criterion, dict):
                    continue
                generated_parts.extend(
                    [
                        str(criterion.get("criterion") or ""),
                        str(criterion.get("description") or ""),
                    ]
                )
        detected = _language_mismatch(" ".join(generated_parts), language)
        if detected is not None:
            issues.append(
                _issue(
                    "quiz.validation.language_mismatch",
                    "The generated quiz does not use the requested language.",
                    expected=language,
                    detected=detected,
                )
            )

        if not validated:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "No usable quiz item survived validation.",
                )
            )
        if issues:
            raise _QuizValidation(issues)
        return title, validated

    def _validate_choices(
        self,
        raw: object,
        *,
        mode: str,
        item: int,
        issues: list[dict[str, Any]],
    ) -> tuple[list[dict[str, str]], list[str]]:
        if not isinstance(raw, list):
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A quiz item has no choices array.",
                    item=item,
                    field="choices",
                )
            )
            return [], []
        if mode in ("numeric", SHORT_ANSWER) and raw:
            issues.append(
                _issue(
                    "quiz.validation.inconsistent_answer_key",
                    "A non-choice item must not include choices.",
                    item=item,
                )
            )
        choices: list[dict[str, str]] = []
        ids: list[str] = []
        for choice in raw:
            if not isinstance(choice, dict):
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz choice was not an object.",
                        item=item,
                    )
                )
                continue
            if set(choice) != QUIZ_CHOICE_KEYS:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz choice must contain only an id and text.",
                        item=item,
                    )
                )
                continue
            choice_id = _clean_text(choice.get("id"), 16)
            text = _clean_text(choice.get("text"), 500)
            if choice_id is None or text is None:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A quiz choice needs a short id and a non-empty text.",
                        item=item,
                    )
                )
                continue
            choices.append({"id": choice_id, "text": text})
            ids.append(choice_id)
        if len(set(ids)) != len(ids):
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A quiz item has duplicate choice ids.",
                    item=item,
                )
            )
        if mode == "multiple_choice" and len(choices) < 2:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A multiple-choice item needs at least two choices.",
                    item=item,
                )
            )
        return choices, ids

    def _validate_rubric(
        self,
        raw: object,
        *,
        item: int,
        issues: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not isinstance(raw, list) or not raw:
            issues.append(
                _issue(
                    "quiz.validation.missing_rubric",
                    "A short-answer item needs at least one rubric criterion.",
                    item=item,
                    field="rubric",
                )
            )
            return []
        if len(raw) > RUBRIC_MAX_CRITERIA:
            issues.append(
                _issue(
                    "quiz.validation.invalid_rubric",
                    "A short-answer rubric has too many criteria.",
                    item=item,
                    field="rubric",
                    max_criteria=RUBRIC_MAX_CRITERIA,
                )
            )
        rubric: list[dict[str, Any]] = []
        ids: list[str] = []
        for index, entry in enumerate(raw):
            if not isinstance(entry, dict) or set(entry) != RUBRIC_KEYS:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_rubric",
                        "A rubric criterion does not match the required schema.",
                        item=item,
                        criterion=index,
                    )
                )
                continue
            criterion = _rubric_criterion(entry)
            if criterion is None:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_rubric",
                        "A rubric criterion needs an id, label, description, and positive weight.",
                        item=item,
                        criterion=index,
                    )
                )
                continue
            rubric.append(criterion)
            ids.append(criterion["id"])
        if len(set(ids)) != len(ids):
            issues.append(
                _issue(
                    "quiz.validation.invalid_rubric",
                    "A short-answer rubric has duplicate criterion ids.",
                    item=item,
                    field="rubric",
                )
            )
        if not rubric:
            issues.append(
                _issue(
                    "quiz.validation.missing_rubric",
                    "A short-answer item has no usable rubric.",
                    item=item,
                    field="rubric",
                )
            )
        return rubric

    def _validate_answer(
        self,
        raw: dict[str, Any],
        *,
        mode: str,
        choice_ids: list[str],
        item: int,
        issues: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        answer = raw.get("answer")
        tolerance = raw.get("tolerance")
        if (
            not isinstance(tolerance, int | float)
            or isinstance(tolerance, bool)
            or not math.isfinite(float(tolerance))
            or float(tolerance) < 0
        ):
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A quiz item needs a finite tolerance of zero or greater.",
                    item=item,
                    field="tolerance",
                )
            )
            return None
        if mode == "multiple_choice":
            if not isinstance(answer, str) or answer not in choice_ids:
                issues.append(
                    _issue(
                        "quiz.validation.inconsistent_answer_key",
                        "The answer key does not point at one of the choices.",
                        item=item,
                    )
                )
                return None
            return {"choice_id": answer}

        if mode == SHORT_ANSWER:
            if not isinstance(answer, str) or not answer.strip():
                issues.append(
                    _issue(
                        "quiz.validation.missing_reference_answer",
                        "A short-answer item needs a reference answer.",
                        item=item,
                        field="answer",
                    )
                )
                return None
            reference_answer = " ".join(answer.split())
            if len(reference_answer) > QUIZ_SHORT_ANSWER_MAX:
                issues.append(
                    _issue(
                        "quiz.validation.invalid_schema",
                        "A short-answer reference answer is too long.",
                        item=item,
                        field="answer",
                    )
                )
                return None
            return {"reference_answer": reference_answer}

        if choice_ids:
            return None
        if not isinstance(answer, str):
            issues.append(
                _issue(
                    "quiz.validation.inconsistent_answer_key",
                    "The numeric answer must be a decimal string.",
                    item=item,
                )
            )
            return None
        try:
            value = float(answer)
        except ValueError:
            issues.append(
                _issue(
                    "quiz.validation.inconsistent_answer_key",
                    "The numeric answer is not a finite number.",
                    item=item,
                )
            )
            return None
        if not math.isfinite(value):
            issues.append(
                _issue(
                    "quiz.validation.inconsistent_answer_key",
                    "The numeric answer is not a finite number.",
                    item=item,
                )
            )
            return None
        return {"value": value, "tolerance": float(tolerance)}

    def _validate_concepts(
        self,
        raw: object,
        *,
        course: str,
        requested: list[str],
        item: int,
        issues: list[dict[str, Any]],
    ) -> list[str]:
        if not isinstance(raw, list) or not raw or not all(isinstance(value, str) for value in raw):
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A quiz item must list at least one concept id.",
                    item=item,
                    field="concept_ids",
                )
            )
            return []
        requested_set = set(requested)
        normalized: list[str] = []
        for value in raw:
            term = " ".join(value.split()).strip()
            if not term:
                continue
            canonical = term.lower()
            match = PAGE_ID_RE.fullmatch(canonical)
            if match is None or match.group("course") != course:
                canonical = f"{course}.concept.{slugify(term)}"
            if canonical not in requested_set:
                issues.append(
                    _issue(
                        "quiz.validation.unknown_concept",
                        "A quiz item referenced a concept outside the request.",
                        item=item,
                        concept_id=canonical,
                    )
                )
                continue
            normalized.append(canonical)
        if not normalized:
            issues.append(
                _issue(
                    "quiz.validation.invalid_schema",
                    "A quiz item did not reference a requested concept.",
                    item=item,
                    field="concept_ids",
                )
            )
        return list(dict.fromkeys(normalized))

    def _validate_citations(
        self,
        raw: object,
        *,
        evidence_by_id: dict[str, QuizEvidence],
        item: int,
        issues: list[dict[str, Any]],
    ) -> tuple[list[str], list[dict[str, Any]]]:
        if not isinstance(raw, list) or not raw or not all(isinstance(value, str) for value in raw):
            issues.append(
                _issue(
                    "quiz.validation.missing_citations",
                    "A quiz item did not cite any evidence.",
                    item=item,
                )
            )
            return [], []
        ids = list(dict.fromkeys(value.strip() for value in raw if value.strip()))
        known = [value for value in ids if value in evidence_by_id]
        unknown = [value for value in ids if value not in evidence_by_id]
        if unknown:
            issues.append(
                _issue(
                    "quiz.validation.unknown_citation",
                    "A quiz item cited evidence outside the supplied set.",
                    item=item,
                    evidence_ids=unknown,
                )
            )
        citations = [evidence_by_id[value].as_citation() for value in known]
        if not citations:
            issues.append(
                _issue(
                    "quiz.validation.missing_citations",
                    "A quiz item did not cite usable evidence.",
                    item=item,
                )
            )
        return known, citations

    def _summary(self, quiz: Quiz, item_count: int) -> dict[str, Any]:
        return {
            "id": str(quiz.id),
            "course": quiz.course,
            "title": quiz.title,
            "mode": quiz.mode,
            "status": quiz.status,
            "tier": quiz.tier,
            "difficulty": quiz.difficulty,
            "language": quiz.language,
            "language_source": quiz.language_source,
            "ai_generated": quiz.ai_generated,
            "origin": quiz.origin,
            "concept_ids": list(quiz.concept_ids or []),
            "item_count": item_count,
            "citation_count": int((quiz.provenance or {}).get("citation_count") or 0),
            "provenance": json_safe(quiz.provenance or {}),
            "error": self._error_summary(quiz.error),
            "created_by": quiz.created_by,
            "created_at": isoformat(quiz.created_at),
            "updated_at": isoformat(quiz.updated_at),
        }

    @staticmethod
    def _error_summary(error: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(error, dict):
            return None
        return {
            "code": error.get("code"),
            "message": error.get("message"),
            "attempts": error.get("attempts"),
        }

    async def _detail(
        self,
        session: AsyncSession,
        quiz: Quiz,
        *,
        include_answers: bool = False,
    ) -> dict[str, Any]:
        rows = list(
            await session.scalars(
                select(QuizItem)
                .where(QuizItem.quiz_id == quiz.id)
                .order_by(QuizItem.position, QuizItem.id)
            )
        )
        item = self._summary(quiz, len(rows))
        resolver = EvidenceResolver(session, public_base_url=self.settings.public_base_url)
        items: list[dict[str, Any]] = []
        for row in rows:
            answer_key = row.answer_key if isinstance(row.answer_key, dict) else {}
            starter_code = answer_key.get("starter_code")
            items.append(
                {
                    "id": str(row.id),
                    "position": row.position,
                    "mode": row.mode,
                    "prompt": row.prompt,
                    "choices": json_safe(row.choices or []),
                    "answer_key": json_safe(answer_key) if include_answers else {},
                    "starter_code": (
                        starter_code if include_answers and isinstance(starter_code, str) else ""
                    ),
                    "rationale": row.rationale if include_answers else "",
                    "difficulty": row.difficulty,
                    "concept_ids": list(row.concept_ids or []),
                    "status": row.status,
                    "ai_generated": row.ai_generated,
                    "citations": await self._item_citations(row, resolver),
                    "created_at": isoformat(row.created_at),
                    "updated_at": isoformat(row.updated_at),
                }
            )
        item["items"] = items
        item["error_detail"] = json_safe(quiz.error) if quiz.error else None
        return item

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict):
                message = error.get("message")
                if isinstance(message, str) and message.strip():
                    return message.strip()[:300]
            if isinstance(error, str) and error.strip():
                return error.strip()[:300]
        text = response.text.strip()
        return text[:300] if text else "no detail"


__all__ = [
    "CODE",
    "JUDGE_CONFIDENCE_THRESHOLD",
    "JUDGE_SCHEMA",
    "JUDGE_SCHEMA_NAME",
    "QUIZ_DIFFICULTIES",
    "QUIZ_MAX_ATTEMPTS",
    "QUIZ_MODES",
    "QUIZ_SCHEMA",
    "QUIZ_SCHEMA_NAME",
    "SHORT_ANSWER_QUIZ_SCHEMA",
    "GeneratedQuiz",
    "QuizDifficulty",
    "QuizError",
    "QuizMode",
    "QuizService",
    "SubmittedAnswer",
]
