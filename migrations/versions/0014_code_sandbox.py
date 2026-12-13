"""Code quiz items backed by registered sandbox exercises.

Revision ID: 0014_code_sandbox
Revises: 0013_short_answer_grading
Create Date: 2026-12-13
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0014_code_sandbox"
down_revision: str | None = "0013_short_answer_grading"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_quizzes_mode", "quizzes", type_="check")
    op.create_check_constraint(
        "ck_quizzes_mode",
        "quizzes",
        "mode IN ('multiple_choice', 'numeric', 'short_answer', 'code')",
    )

    op.drop_constraint("ck_quiz_items_mode", "quiz_items", type_="check")
    op.create_check_constraint(
        "ck_quiz_items_mode",
        "quiz_items",
        "mode IN ('multiple_choice', 'numeric', 'short_answer', 'code')",
    )
    op.create_check_constraint(
        "ck_quiz_items_code_exercise",
        "quiz_items",
        "mode <> 'code' OR (length(btrim(coalesce(answer_key ->> 'exercise_id', ''))) > 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_quiz_items_code_exercise", "quiz_items", type_="check")
    op.drop_constraint("ck_quiz_items_mode", "quiz_items", type_="check")
    op.create_check_constraint(
        "ck_quiz_items_mode",
        "quiz_items",
        "mode IN ('multiple_choice', 'numeric', 'short_answer')",
    )

    op.drop_constraint("ck_quizzes_mode", "quizzes", type_="check")
    op.create_check_constraint(
        "ck_quizzes_mode",
        "quizzes",
        "mode IN ('multiple_choice', 'numeric', 'short_answer')",
    )
