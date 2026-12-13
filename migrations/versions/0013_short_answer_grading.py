"""Short-answer quiz items, rubric grading, and grade review.

Revision ID: 0013_short_answer_grading
Revises: 0012_concept_mastery
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0013_short_answer_grading"
down_revision: str | None = "0012_concept_mastery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_quizzes_mode", "quizzes", type_="check")
    op.create_check_constraint(
        "ck_quizzes_mode",
        "quizzes",
        "mode IN ('multiple_choice', 'numeric', 'short_answer')",
    )

    op.drop_constraint("ck_quiz_items_mode", "quiz_items", type_="check")
    op.create_check_constraint(
        "ck_quiz_items_mode",
        "quiz_items",
        "mode IN ('multiple_choice', 'numeric', 'short_answer')",
    )
    op.create_check_constraint(
        "ck_quiz_items_short_answer_rubric",
        "quiz_items",
        "mode <> 'short_answer' OR ("
        "jsonb_typeof(answer_key -> 'rubric') = 'array' AND "
        "jsonb_array_length(answer_key -> 'rubric') > 0 AND "
        "length(btrim(coalesce(answer_key ->> 'reference_answer', ''))) > 0"
        ")",
    )
    op.create_check_constraint(
        "ck_quiz_items_short_answer_evidence",
        "quiz_items",
        "mode <> 'short_answer' OR jsonb_array_length(citations) > 0",
    )

    op.drop_constraint("ck_review_items_kind", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_items_kind",
        "review_items",
        "kind IN ('wiki_page', 'quiz_item', 'short_answer_grade', 'exam_simulation')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_review_items_kind", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_items_kind",
        "review_items",
        "kind IN ('wiki_page', 'quiz_item', 'exam_simulation')",
    )

    op.drop_constraint(
        "ck_quiz_items_short_answer_evidence",
        "quiz_items",
        type_="check",
    )
    op.drop_constraint(
        "ck_quiz_items_short_answer_rubric",
        "quiz_items",
        type_="check",
    )
    op.drop_constraint("ck_quiz_items_mode", "quiz_items", type_="check")
    op.create_check_constraint(
        "ck_quiz_items_mode",
        "quiz_items",
        "mode IN ('multiple_choice', 'numeric')",
    )

    op.drop_constraint("ck_quizzes_mode", "quizzes", type_="check")
    op.create_check_constraint(
        "ck_quizzes_mode",
        "quizzes",
        "mode IN ('multiple_choice', 'numeric')",
    )
