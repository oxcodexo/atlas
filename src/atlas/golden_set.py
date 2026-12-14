"""Golden-set data, citation checks, and answer scoring.

The module deliberately has no network, database, or model dependencies. The
manual runner in ``scripts/evaluate_golden_set.py`` supplies the live gateway,
study API, and audit log, while tests exercise this contract offline.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import yaml

from atlas.scopes import COURSE_CODES, Course
from atlas.sensitivity import COURSE_SENSITIVITY, may_leave_machine
from atlas.wiki import PAGE_ID_RE

GOLDEN_SET_SCHEMA = "atlas/golden-set/v1"
DIFFICULTIES = ("easy", "medium", "hard")
LANGUAGES = ("en", "fr")
DEFAULT_QUESTION_COUNT = 20


class GoldenSetError(ValueError):
    """A golden set that violates the versioned contract."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = tuple(errors)
        super().__init__("\n".join(self.errors))


@dataclass(frozen=True)
class GoldenCitation:
    source_title: str
    page: int
    quote: str


@dataclass(frozen=True)
class KeyPoint:
    id: str
    text: str
    any_of: tuple[str, ...]


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    question: str
    language: str
    difficulty: str
    concept_ids: tuple[str, ...]
    reference_answer: str
    key_points: tuple[KeyPoint, ...]
    citations: tuple[GoldenCitation, ...]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class GoldenSet:
    schema: str
    course: Course
    version: int
    updated_at: str
    questions: tuple[GoldenQuestion, ...]
    sha256: str
    path: Path | None = None

    def metadata(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "course": self.course,
            "version": self.version,
            "updated_at": self.updated_at,
            "path": str(self.path) if self.path is not None else None,
            "sha256": self.sha256,
            "question_count": len(self.questions),
        }


def load_golden_set(
    path: Path,
    *,
    expected_questions: int | None = DEFAULT_QUESTION_COUNT,
) -> GoldenSet:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise GoldenSetError([f"cannot read {path}: {exc}"]) from exc
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise GoldenSetError([f"{path} is not valid YAML: {exc}"]) from exc
    return parse_golden_set(
        data,
        sha256=hashlib.sha256(raw).hexdigest(),
        path=path,
        expected_questions=expected_questions,
    )


def parse_golden_set(
    data: object,
    *,
    sha256: str = "",
    path: Path | None = None,
    expected_questions: int | None = DEFAULT_QUESTION_COUNT,
) -> GoldenSet:
    errors: list[str] = []
    if not isinstance(data, dict):
        raise GoldenSetError(["golden set must be a YAML mapping"])
    root = cast(dict[str, Any], data)

    schema = _text(root.get("schema"))
    if schema != GOLDEN_SET_SCHEMA:
        errors.append(f"schema must be {GOLDEN_SET_SCHEMA}")

    course = _text(root.get("course"))
    valid_course: Course | None = None
    if course is None:
        errors.append("course must be a non-empty string")
    elif course not in COURSE_CODES:
        errors.append(f"course must be one of {', '.join(COURSE_CODES)}")
    else:
        valid_course = cast(Course, course)

    version = root.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        errors.append("version must be a positive integer")
        version = 1

    updated_at = _text(root.get("updated_at"))
    if updated_at is None:
        errors.append("updated_at must be a non-empty string")
        updated_at = ""
    else:
        try:
            date.fromisoformat(updated_at)
        except ValueError:
            errors.append("updated_at must be an ISO date (YYYY-MM-DD)")

    raw_questions = root.get("questions")
    questions: list[GoldenQuestion] = []
    if not isinstance(raw_questions, list):
        errors.append("questions must be a list")
        raw_questions = []
    else:
        _reject_duplicate_question_ids(raw_questions, errors)
        for index, raw_question in enumerate(raw_questions):
            question = _parse_question(raw_question, index, valid_course, errors)
            if question is not None:
                questions.append(question)

    if expected_questions is not None and len(raw_questions) != expected_questions:
        errors.append(f"expected {expected_questions} questions, found {len(raw_questions)}")

    if errors:
        raise GoldenSetError(errors)
    assert valid_course is not None

    return GoldenSet(
        schema=GOLDEN_SET_SCHEMA,
        course=valid_course,
        version=version,
        updated_at=updated_at,
        questions=tuple(questions),
        sha256=sha256,
        path=path,
    )


def _reject_duplicate_question_ids(raw_questions: list[Any], errors: list[str]) -> None:
    seen: set[str] = set()
    for raw_question in raw_questions:
        if not isinstance(raw_question, dict):
            continue
        question_id = _text(cast(dict[str, Any], raw_question).get("id"))
        if question_id is None:
            continue
        if question_id in seen:
            errors.append(f"duplicate question id {question_id!r}")
        else:
            seen.add(question_id)


def _parse_question(
    raw: object,
    index: int,
    course: Course | None,
    errors: list[str],
) -> GoldenQuestion | None:
    context = f"questions[{index}]"
    if not isinstance(raw, dict):
        errors.append(f"{context} must be a mapping")
        return None
    body = cast(dict[str, Any], raw)

    question_id = _required_text(body, "id", context, errors)
    question_text = _required_text(body, "question", context, errors)
    language = _required_text(body, "language", context, errors)
    difficulty = _required_text(body, "difficulty", context, errors)
    reference_answer = _required_text(body, "reference_answer", context, errors)

    if language is not None and language not in LANGUAGES:
        errors.append(f"{context}.language must be one of {', '.join(LANGUAGES)}")
    if difficulty is not None and difficulty not in DIFFICULTIES:
        errors.append(f"{context}.difficulty must be one of {', '.join(DIFFICULTIES)}")

    concept_ids = _string_list(body.get("concept_ids"), f"{context}.concept_ids", errors)
    if not concept_ids:
        errors.append(f"{context}.concept_ids must contain at least one concept")
    if course is not None:
        prefix = f"{course}.concept."
        for concept_id in concept_ids:
            if not concept_id.startswith(prefix) or PAGE_ID_RE.fullmatch(concept_id) is None:
                errors.append(
                    f"{context}.concept_ids entry {concept_id!r} must be an "
                    f"'{prefix}<slug>' page ID"
                )

    tags = _string_list(body.get("tags"), f"{context}.tags", errors, allow_missing=True)

    key_points = _parse_key_points(body.get("key_points"), context, errors)
    citations = _parse_citations(body.get("citations"), context, errors)

    if (
        question_id is None
        or question_text is None
        or language is None
        or difficulty is None
        or reference_answer is None
    ):
        return None

    return GoldenQuestion(
        id=question_id,
        question=question_text,
        language=language,
        difficulty=difficulty,
        concept_ids=tuple(concept_ids),
        reference_answer=reference_answer,
        key_points=tuple(key_points),
        citations=tuple(citations),
        tags=tuple(tags),
    )


def _parse_key_points(raw: object, context: str, errors: list[str]) -> list[KeyPoint]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{context}.key_points must contain at least one key point")
        return []

    points: list[KeyPoint] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw):
        item_context = f"{context}.key_points[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_context} must be a mapping")
            continue
        body = cast(dict[str, Any], item)
        point_id = _required_text(body, "id", item_context, errors)
        text = _required_text(body, "text", item_context, errors)
        any_of = _string_list(body.get("any_of"), f"{item_context}.any_of", errors)
        if not any_of:
            errors.append(f"{item_context}.any_of must contain at least one phrase")
        if point_id is not None:
            if point_id in seen_ids:
                errors.append(f"{item_context}.id {point_id!r} is duplicated")
            seen_ids.add(point_id)
        if point_id is None or text is None or not any_of:
            continue
        points.append(KeyPoint(id=point_id, text=text, any_of=tuple(any_of)))
    return points


def _parse_citations(raw: object, context: str, errors: list[str]) -> list[GoldenCitation]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{context}.citations must contain at least one reference citation")
        return []

    citations: list[GoldenCitation] = []
    for index, item in enumerate(raw):
        item_context = f"{context}.citations[{index}]"
        if not isinstance(item, dict):
            errors.append(f"{item_context} must be a mapping")
            continue
        body = cast(dict[str, Any], item)
        source_title = _required_text(body, "source_title", item_context, errors)
        quote = _required_text(body, "quote", item_context, errors)
        page = body.get("page")
        if not isinstance(page, int) or isinstance(page, bool) or page < 1:
            errors.append(f"{item_context}.page must be a positive integer")
            page_value: int | None = None
        else:
            page_value = page
        if source_title is None or quote is None or page_value is None:
            continue
        citations.append(GoldenCitation(source_title=source_title, page=page_value, quote=quote))
    return citations


def _required_text(
    body: Mapping[str, Any],
    key: str,
    context: str,
    errors: list[str],
) -> str | None:
    value = _text(body.get(key))
    if value is None:
        errors.append(f"{context}.{key} must be a non-empty string")
    return value


def _string_list(
    value: object,
    context: str,
    errors: list[str],
    *,
    allow_missing: bool = False,
) -> list[str]:
    if value is None and allow_missing:
        return []
    if not isinstance(value, list):
        errors.append(f"{context} must be a list of strings")
        return []
    result: list[str] = []
    for index, item in enumerate(value):
        text = _text(item)
        if text is None:
            errors.append(f"{context}[{index}] must be a non-empty string")
            continue
        result.append(text)
    return result


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def normalize_for_matching(text: str) -> str:
    """Fold accents, case, punctuation, and whitespace for phrase matching."""

    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(character for character in decomposed if not unicodedata.combining(character))
    return " ".join(
        "".join(character if character.isalnum() else " " for character in plain).split()
    )


@dataclass(frozen=True)
class AnswerCitation:
    url: str
    source_id: str
    page: int | None


_SOURCE_URL_RE = re.compile(
    r"(?P<url>(?:https?://[^\s<>\"'()\[\]]+)?/sources/"
    r"(?P<source_id>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"(?:\?[^\s<>\"'()\[\]]*)?)"
)


def extract_citations(answer: str) -> list[AnswerCitation]:
    citations: list[AnswerCitation] = []
    seen: set[tuple[str, int | None]] = set()
    for match in _SOURCE_URL_RE.finditer(answer):
        url = match.group("url").rstrip(".,;:")
        source_id = match.group("source_id")
        page_values = parse_qs(urlparse(url).query).get("page", [])
        page = int(page_values[0]) if page_values and page_values[0].isdigit() else None
        key = (source_id, page)
        if key in seen:
            continue
        seen.add(key)
        citations.append(AnswerCitation(url=url, source_id=source_id, page=page))
    return citations


@dataclass(frozen=True)
class SourceRecord:
    id: str
    title: str
    sensitivity: str
    page_count: int
    status: str
    version: int


class SourceCatalog:
    def __init__(self, sources: Iterable[SourceRecord]) -> None:
        self._by_id = {source.id: source for source in sources}
        self._by_title: dict[str, list[SourceRecord]] = {}
        for source in self._by_id.values():
            key = normalize_for_matching(source.title)
            self._by_title.setdefault(key, []).append(source)

    def by_id(self, source_id: str) -> SourceRecord | None:
        return self._by_id.get(source_id)

    def by_title_matches(self, title: str) -> list[SourceRecord]:
        return list(self._by_title.get(normalize_for_matching(title), []))


@dataclass(frozen=True)
class CitationCheck:
    url: str
    source_id: str
    page: int | None
    source_title: str | None
    valid: bool
    problem: str | None
    matches_reference: bool


def check_answer_citations(
    citations: Sequence[AnswerCitation],
    catalog: SourceCatalog,
    references: Sequence[GoldenCitation],
) -> list[CitationCheck]:
    reference_pairs = {
        (source.id, citation.page)
        for citation in references
        for source in catalog.by_title_matches(citation.source_title)
    }

    checks: list[CitationCheck] = []
    for citation in citations:
        source = catalog.by_id(citation.source_id)
        problem: str | None = None
        if source is None:
            problem = "source_not_found"
        elif source.status != "ready":
            problem = "source_not_ready"
        elif not may_leave_machine(source.sensitivity):
            problem = "sensitivity_not_course"
        elif citation.page is None:
            problem = "missing_page"
        elif citation.page < 1 or citation.page > source.page_count:
            problem = "page_out_of_range"

        valid = problem is None
        checks.append(
            CitationCheck(
                url=citation.url,
                source_id=citation.source_id,
                page=citation.page,
                source_title=source.title if source is not None else None,
                valid=valid,
                problem=problem,
                matches_reference=(
                    valid and (citation.source_id, citation.page or 0) in reference_pairs
                ),
            )
        )
    return checks


@dataclass(frozen=True)
class KeyPointCheck:
    id: str
    text: str
    matched: bool
    phrase: str | None


@dataclass(frozen=True)
class AnswerScore:
    coverage: float
    correct: bool
    points: tuple[KeyPointCheck, ...]


def score_answer(answer: str, question: GoldenQuestion) -> AnswerScore:
    normalized_answer = normalize_for_matching(answer)
    points: list[KeyPointCheck] = []
    for point in question.key_points:
        matched_phrase: str | None = None
        for phrase in point.any_of:
            normalized_phrase = normalize_for_matching(phrase)
            if normalized_phrase and normalized_phrase in normalized_answer:
                matched_phrase = phrase
                break
        points.append(
            KeyPointCheck(
                id=point.id,
                text=point.text,
                matched=matched_phrase is not None,
                phrase=matched_phrase,
            )
        )
    matched = sum(1 for point in points if point.matched)
    coverage = matched / len(points) if points else 0.0
    return AnswerScore(
        coverage=coverage,
        correct=bool(points) and matched == len(points),
        points=tuple(points),
    )


@dataclass(frozen=True)
class ReferenceCheck:
    question_id: str
    source_title: str
    page: int
    status: str
    source_id: str | None = None
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "source_title": self.source_title,
            "page": self.page,
            "status": self.status,
            "source_id": self.source_id,
            "detail": self.detail,
        }


def validate_references(
    golden_set: GoldenSet,
    catalog: SourceCatalog,
    page_texts: Mapping[tuple[str, int], str | None],
) -> list[ReferenceCheck]:
    checks: list[ReferenceCheck] = []
    for question in golden_set.questions:
        for citation in question.citations:
            matches = catalog.by_title_matches(citation.source_title)
            if not matches:
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "source_not_found",
                        detail="no ingested source has this title",
                    )
                )
                continue
            if len(matches) > 1:
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "source_ambiguous",
                        detail=f"{len(matches)} sources have this title",
                    )
                )
                continue

            source = matches[0]
            if source.status != "ready":
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "source_not_ready",
                        source_id=source.id,
                        detail=f"the source is {source.status}",
                    )
                )
                continue
            if not may_leave_machine(source.sensitivity):
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "sensitivity_not_course",
                        source_id=source.id,
                        detail=f"the source is {source.sensitivity}, not {COURSE_SENSITIVITY}",
                    )
                )
                continue
            if citation.page > source.page_count:
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "page_out_of_range",
                        source_id=source.id,
                        detail=f"the source has {source.page_count} pages",
                    )
                )
                continue

            text = page_texts.get((source.id, citation.page))
            if text is None:
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "page_unavailable",
                        source_id=source.id,
                        detail="the page text could not be read",
                    )
                )
                continue
            if normalize_for_matching(citation.quote) not in normalize_for_matching(text):
                checks.append(
                    _reference_check(
                        question,
                        citation,
                        "quote_missing",
                        source_id=source.id,
                        detail="the quote no longer appears on this page",
                    )
                )
                continue

            checks.append(
                _reference_check(
                    question,
                    citation,
                    "ok",
                    source_id=source.id,
                )
            )
    return checks


def _reference_check(
    question: GoldenQuestion,
    citation: GoldenCitation,
    status: str,
    *,
    source_id: str | None = None,
    detail: str | None = None,
) -> ReferenceCheck:
    return ReferenceCheck(
        question_id=question.id,
        source_title=citation.source_title,
        page=citation.page,
        status=status,
        source_id=source_id,
        detail=detail,
    )
