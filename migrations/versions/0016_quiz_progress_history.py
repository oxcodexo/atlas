"""Durable quiz progress and self-contained attempt history.

Revision ID: 0016_quiz_progress_history
Revises: 0015_backups_usage
Create Date: 2026-12-16
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016_quiz_progress_history"
down_revision: str | None = "0015_backups_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quiz_progress",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("quiz_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("current_item_id", sa.String(length=100), nullable=True),
        sa.Column(
            "answers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("quiz_id", "user_id", name="uq_quiz_progress_quiz_user"),
    )
    op.create_index("ix_quiz_progress_quiz_id", "quiz_progress", ["quiz_id"])
    op.create_index("ix_quiz_progress_user_id", "quiz_progress", ["user_id"])
    op.create_index(
        "ix_quiz_progress_user_updated",
        "quiz_progress",
        ["user_id", "updated_at"],
    )

    op.add_column("quiz_attempts", sa.Column("course", sa.String(length=16), nullable=True))
    op.add_column("quiz_attempts", sa.Column("quiz_title", sa.String(length=300), nullable=True))
    op.add_column("quiz_attempts", sa.Column("tier", sa.String(length=16), nullable=True))
    op.add_column("quiz_attempts", sa.Column("difficulty", sa.String(length=16), nullable=True))
    op.add_column(
        "quiz_attempts",
        sa.Column(
            "quiz_provenance",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.execute(
        """
        UPDATE quiz_attempts
        SET course = quizzes.course,
            quiz_title = quizzes.title,
            tier = quizzes.tier,
            difficulty = quizzes.difficulty,
            quiz_provenance = COALESCE(quizzes.provenance, '{}'::jsonb)
        FROM quizzes
        WHERE quiz_attempts.quiz_id = quizzes.id
        """
    )
    op.execute(
        """
        UPDATE quiz_attempts
        SET course = COALESCE(course, ''),
            quiz_title = COALESCE(quiz_title, ''),
            tier = COALESCE(tier, 'normal'),
            difficulty = COALESCE(difficulty, 'mixed'),
            quiz_provenance = COALESCE(quiz_provenance, '{}'::jsonb)
        """
    )
    op.alter_column("quiz_attempts", "course", nullable=False)
    op.alter_column("quiz_attempts", "quiz_title", nullable=False)
    op.alter_column("quiz_attempts", "tier", nullable=False)
    op.alter_column("quiz_attempts", "difficulty", nullable=False)
    op.alter_column("quiz_attempts", "quiz_provenance", nullable=False)

    op.drop_constraint(
        "quiz_attempts_quiz_id_fkey",
        "quiz_attempts",
        type_="foreignkey",
    )
    op.alter_column("quiz_attempts", "quiz_id", nullable=True)
    op.create_foreign_key(
        "quiz_attempts_quiz_id_fkey",
        "quiz_attempts",
        "quizzes",
        ["quiz_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "quiz_attempts_quiz_id_fkey",
        "quiz_attempts",
        type_="foreignkey",
    )
    # Attempts whose quiz was deleted cannot be linked back to a live quiz.
    op.execute("DELETE FROM quiz_attempts WHERE quiz_id IS NULL")
    op.alter_column("quiz_attempts", "quiz_id", nullable=False)
    op.create_foreign_key(
        "quiz_attempts_quiz_id_fkey",
        "quiz_attempts",
        "quizzes",
        ["quiz_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_column("quiz_attempts", "quiz_provenance")
    op.drop_column("quiz_attempts", "difficulty")
    op.drop_column("quiz_attempts", "tier")
    op.drop_column("quiz_attempts", "quiz_title")
    op.drop_column("quiz_attempts", "course")

    op.drop_index("ix_quiz_progress_user_updated", table_name="quiz_progress")
    op.drop_index("ix_quiz_progress_user_id", table_name="quiz_progress")
    op.drop_index("ix_quiz_progress_quiz_id", table_name="quiz_progress")
    op.drop_table("quiz_progress")
