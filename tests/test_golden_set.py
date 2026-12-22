from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from atlas.golden_set import (
    GoldenCitation,
    GoldenSetError,
    KeyPoint,
    SourceCatalog,
    SourceRecord,
    check_answer_citations,
    extract_citations,
    load_golden_set,
    parse_golden_set,
    score_answer,
    validate_references,
)
from atlas.scopes import COURSE_CODES
from atlas.wiki import PAGE_ID_RE

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_SET_PATH = REPO_ROOT / "evals" / "ada" / "golden-set.yaml"
EULER_GOLDEN_SET_PATH = REPO_ROOT / "evals" / "euler" / "golden-set.yaml"
SOURCE_ID = "7e27a6ba-8adf-4fc9-a9b6-86966d86484e"
RESTRICTED_ID = "f23473f4-4991-4811-b0d6-751ca37c40de"
ARCHIVED_ID = "b6a0d7d8-2f4d-4f1e-9a5a-3f6b7c8d9e0f"  # failed non-ready fixture
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"


def question_data(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "ada-gs-01",
        "question": "Qu'est-ce qu'une variable ?",
        "language": "fr",
        "difficulty": "easy",
        "concept_ids": ["ada.concept.variables"],
        "tags": ["variables"],
        "reference_answer": "Une variable référence une valeur.",
        "key_points": [
            {
                "id": "K1",
                "text": "A variable references a value.",
                "any_of": ["référence une valeur", "references a value"],
            }
        ],
        "citations": [
            {
                "source_title": "Python Bases et boucles",
                "page": 8,
                "quote": "Une variable est un nom qui référence une valeur stockée en mémoire.",
            }
        ],
    }
    body.update(overrides)
    return body


def golden_data(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "schema": "atlas/golden-set/v1",
        "course": "ada",
        "version": 1,
        "updated_at": "2026-12-13",
        "questions": [question_data()],
    }
    body.update(overrides)
    return body


def catalog() -> SourceCatalog:
    return SourceCatalog(
        [
            SourceRecord(
                id=SOURCE_ID,
                title="Python Bases et boucles",
                sensitivity="course",
                page_count=69,
                status="ready",
                version=1,
            ),
            SourceRecord(
                id=RESTRICTED_ID,
                title="ADA smoke restricted fixture",
                sensitivity="restricted",
                page_count=1,
                status="ready",
                version=1,
            ),
            SourceRecord(
                id=ARCHIVED_ID,
                title="Failed ADA slides",
                sensitivity="course",
                page_count=1,
                status="failed",
                version=1,
            ),
        ]
    )


@pytest.mark.parametrize(
    ("path", "course"),
    [
        pytest.param(REPO_ROOT / "evals" / course / "golden-set.yaml", course, id=course)
        for course in COURSE_CODES
    ],
)
def test_repository_golden_set_has_twenty_complete_questions(path: Path, course: str) -> None:
    golden = load_golden_set(path)

    assert golden.course == course
    assert golden.version >= 1
    assert len(golden.questions) == 20
    assert len({question.id for question in golden.questions}) == 20
    assert len(golden.sha256) == 64
    assert {question.difficulty for question in golden.questions} == {"easy", "medium", "hard"}
    for question in golden.questions:
        assert question.id.startswith(f"{course}-gs-")
        assert question.question.strip()
        assert question.reference_answer.strip()
        assert question.key_points
        assert question.citations
        assert question.concept_ids
        assert all(
            concept.startswith(f"{course}.concept.") and PAGE_ID_RE.fullmatch(concept)
            for concept in question.concept_ids
        )
        assert all(citation.source_title.strip() for citation in question.citations)
        assert all(citation.page >= 1 for citation in question.citations)
        assert all(citation.quote.strip() for citation in question.citations)


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(REPO_ROOT / "evals" / course / "golden-set.yaml", id=course)
        for course in COURSE_CODES
    ],
)
def test_repository_golden_set_reference_answers_score(path: Path) -> None:
    golden = load_golden_set(path)

    misses = [
        (question.id, check.id)
        for question in golden.questions
        for check in score_answer(question.reference_answer, question).points
        if not check.matched
    ]

    assert misses == []


@pytest.mark.parametrize("course", [course for course in COURSE_CODES if course != "ada"])
def test_each_replicated_course_ships_a_starter_source_asset(course: str) -> None:
    sources_dir = REPO_ROOT / "evals" / course / "sources"

    assert (sources_dir / "README.md").is_file()
    pdfs = list(sources_dir.glob("*.pdf"))
    assert len(pdfs) == 1
    assert pdfs[0].stat().st_size > 0


def test_parse_golden_set_accepts_euler_concepts() -> None:
    golden = parse_golden_set(
        golden_data(
            course="euler",
            questions=[
                question_data(
                    id="euler-gs-01",
                    concept_ids=["euler.concept.matrices"],
                )
            ],
        ),
        expected_questions=1,
    )

    assert golden.course == "euler"
    assert golden.questions[0].concept_ids == ("euler.concept.matrices",)


def test_parse_golden_set_rejects_concepts_from_another_course() -> None:
    data = golden_data(
        course="euler",
        questions=[question_data(concept_ids=["ada.concept.variables"])],
    )

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=1)

    assert "must be an 'euler.concept.<slug>' page ID" in "\n".join(info.value.errors)


def test_parse_golden_set_rejects_an_unknown_course() -> None:
    data = golden_data(
        course="new",
        questions=[question_data(concept_ids=["new.concept.variables"])],
    )

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=1)

    assert "course must be one of" in "\n".join(info.value.errors)


def test_parse_golden_set_reports_duplicate_ids_and_missing_fields() -> None:
    data = golden_data(
        questions=[
            question_data(),
            question_data(id="ada-gs-01", question="", reference_answer=""),
        ]
    )

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=2)

    errors = "\n".join(info.value.errors)
    assert "duplicate question id 'ada-gs-01'" in errors
    assert "questions[1].question" in errors
    assert "questions[1].reference_answer" in errors


def test_parse_golden_set_requires_the_expected_question_count() -> None:
    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(golden_data(), expected_questions=20)

    assert "expected 20 questions, found 1" in "\n".join(info.value.errors)


def test_parse_golden_set_rejects_an_unsupported_schema() -> None:
    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(golden_data(schema="atlas/golden-set/v0"), expected_questions=1)

    assert "schema must be atlas/golden-set/v1" in "\n".join(info.value.errors)


def test_parse_golden_set_requires_a_valid_concept_page_id() -> None:
    data = golden_data(
        questions=[
            question_data(
                concept_ids=["ada.concept.for_loops"],
            )
        ]
    )

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=1)

    assert "must be an 'ada.concept.<slug>' page ID" in "\n".join(info.value.errors)


def test_parse_golden_set_requires_an_iso_updated_at_date() -> None:
    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(golden_data(updated_at="December 13, 2026"), expected_questions=1)

    assert "updated_at must be an ISO date" in "\n".join(info.value.errors)


def test_extract_citations_reads_relative_and_absolute_viewer_links() -> None:
    answer = (
        f"Voir [la page](http://127.0.0.1:8000/sources/{SOURCE_ID}?page=8&bbox=0.1,0.2,0.3,0.4), "
        f"puis /sources/{SOURCE_ID}?bbox=0.2,0.2,0.4,0.4&page=9. "
        "Le lien /wiki/ada.concept.variables ne compte pas."
    )

    citations = extract_citations(answer)

    assert [(citation.source_id, citation.page) for citation in citations] == [
        (SOURCE_ID, 8),
        (SOURCE_ID, 9),
    ]
    assert citations[0].url.startswith("http://127.0.0.1:8000/sources/")
    assert citations[1].url.startswith("/sources/")


def test_extract_citations_deduplicates_the_same_source_page() -> None:
    answer = f"/sources/{SOURCE_ID}?page=8 and /sources/{SOURCE_ID}?bbox=0.1,0.1,0.2,0.2&page=8"

    assert len(extract_citations(answer)) == 1


def test_check_answer_citations_reports_invalid_sources_pages_and_sensitivity() -> None:
    answer = " ".join(
        [
            f"/sources/{SOURCE_ID}?page=8",
            f"/sources/{SOURCE_ID}?page=99",
            f"/sources/{RESTRICTED_ID}?page=1",
            f"/sources/{ARCHIVED_ID}?page=1",
            f"/sources/{UNKNOWN_ID}?page=1",
        ]
    )
    references = [
        GoldenCitation(
            source_title="Python Bases et boucles",
            page=8,
            quote="Une variable est un nom qui référence une valeur stockée en mémoire.",
        )
    ]

    checks = check_answer_citations(extract_citations(answer), catalog(), references)

    assert [check.problem for check in checks] == [
        None,
        "page_out_of_range",
        "sensitivity_not_course",
        "source_not_ready",
        "source_not_found",
    ]
    assert [check.valid for check in checks] == [True, False, False, False, False]
    assert checks[0].matches_reference is True
    assert checks[0].source_title == "Python Bases et boucles"


def test_score_answer_is_accent_case_and_punctuation_insensitive() -> None:
    golden = parse_golden_set(
        golden_data(
            questions=[
                question_data(
                    key_points=[
                        {
                            "id": "K1",
                            "text": "A variable references a value.",
                            "any_of": ["référence une valeur", "references a value"],
                        },
                        {
                            "id": "K2",
                            "text": "It is created at first assignment.",
                            "any_of": ["première affectation", "first assignment"],
                        },
                    ]
                )
            ]
        ),
        expected_questions=1,
    )
    question = golden.questions[0]

    answer = (
        "Une variable est un nom qui reference une valeur stockee en memoire. "
        "C'est cree lors de sa premiere affectation."
    )
    score = score_answer(answer, question)

    assert score.correct is True
    assert score.coverage == 1.0
    assert [point.matched for point in score.points] == [True, True]


def test_score_answer_reports_the_missing_key_points() -> None:
    golden = parse_golden_set(
        golden_data(
            questions=[
                question_data(
                    key_points=[
                        {
                            "id": "K1",
                            "text": "A variable references a value.",
                            "any_of": ["référence une valeur"],
                        },
                        {
                            "id": "K2",
                            "text": "It is created at first assignment.",
                            "any_of": ["première affectation", "first assignment"],
                        },
                    ]
                )
            ]
        ),
        expected_questions=1,
    )

    score = score_answer("Une variable référence une valeur.", golden.questions[0])

    assert score.correct is False
    assert score.coverage == 0.5
    assert [(point.id, point.matched) for point in score.points] == [
        ("K1", True),
        ("K2", False),
    ]


def test_validate_references_checks_titles_pages_and_quotes() -> None:
    golden = parse_golden_set(
        golden_data(
            questions=[
                question_data(
                    citations=[
                        {
                            "source_title": "Python Bases et boucles",
                            "page": 8,
                            "quote": (
                                "Une variable est un nom qui référence une valeur "
                                "stockée en mémoire."
                            ),
                        },
                        {
                            "source_title": "Missing source",
                            "page": 1,
                            "quote": "Anything",
                        },
                        {
                            "source_title": "Python Bases et boucles",
                            "page": 99,
                            "quote": "Anything",
                        },
                    ]
                )
            ]
        ),
        expected_questions=1,
    )

    checks = validate_references(
        golden,
        catalog(),
        {
            (SOURCE_ID, 8): (
                "Une variable est un nom qui reference une valeur stockee en memoire. "
                "Elle est créée lors de sa première affectation."
            )
        },
    )

    assert [check.status for check in checks] == [
        "ok",
        "source_not_found",
        "page_out_of_range",
    ]
    assert checks[0].source_id == SOURCE_ID


def test_validate_references_rejects_non_course_sources() -> None:
    golden = parse_golden_set(
        golden_data(
            questions=[
                question_data(
                    citations=[
                        {
                            "source_title": "ADA smoke restricted fixture",
                            "page": 1,
                            "quote": "Restricted text.",
                        }
                    ]
                )
            ]
        ),
        expected_questions=1,
    )

    checks = validate_references(
        golden,
        catalog(),
        {(RESTRICTED_ID, 1): "Restricted text."},
    )

    assert checks[0].status == "sensitivity_not_course"
    assert checks[0].source_id == RESTRICTED_ID


def test_validate_references_rejects_non_ready_sources() -> None:
    golden = parse_golden_set(
        golden_data(
            questions=[
                question_data(
                    citations=[
                        {
                            "source_title": "Failed ADA slides",
                            "page": 1,
                            "quote": "Failed text.",
                        }
                    ]
                )
            ]
        ),
        expected_questions=1,
    )

    checks = validate_references(
        golden,
        catalog(),
        {(ARCHIVED_ID, 1): "Failed text."},
    )

    assert checks[0].status == "source_not_ready"
    assert checks[0].source_id == ARCHIVED_ID


def test_validate_references_flags_a_stale_quote() -> None:
    golden = parse_golden_set(golden_data(), expected_questions=1)

    checks = validate_references(
        golden,
        catalog(),
        {(SOURCE_ID, 8): "Le texte de cette page a changé."},
    )

    assert checks[0].status == "quote_missing"


def test_key_point_requires_at_least_one_phrase() -> None:
    data = golden_data(
        questions=[
            question_data(
                key_points=[
                    {
                        "id": "K1",
                        "text": "A variable references a value.",
                        "any_of": [],
                    }
                ]
            )
        ]
    )

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=1)

    assert "key_points[0].any_of" in "\n".join(info.value.errors)


def test_question_requires_a_citation() -> None:
    data = golden_data(questions=[question_data(citations=[])])

    with pytest.raises(GoldenSetError) as info:
        parse_golden_set(data, expected_questions=1)

    assert "citations must contain at least one reference citation" in "\n".join(info.value.errors)


def test_key_point_is_a_value_object() -> None:
    point = KeyPoint(id="K1", text="A point.", any_of=("phrase",))

    assert point.any_of == ("phrase",)
