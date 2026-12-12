"""Per-concept Beta mastery and prerequisite edges.

Revision ID: 0012_concept_mastery
Revises: 0011_quiz_attempts
Create Date: 2026-12-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_concept_mastery"
down_revision: str | None = "0011_quiz_attempts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "concept_mastery",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("concept_id", sa.String(length=200), nullable=False),
        sa.Column("course", sa.String(length=16), nullable=False),
        sa.Column("alpha", sa.Float(), server_default="2.0", nullable=False),
        sa.Column("beta", sa.Float(), server_default="2.0", nullable=False),
        sa.Column("last_evidence_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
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
        sa.CheckConstraint("alpha > 0 AND beta > 0", name="ck_concept_mastery_positive"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "concept_id", name="uq_concept_mastery_user_concept"),
    )
    op.create_index(
        "ix_concept_mastery_user_course",
        "concept_mastery",
        ["user_id", "course"],
    )

    op.create_table(
        "concept_edges",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("course", sa.String(length=16), nullable=False),
        sa.Column("prerequisite_id", sa.String(length=200), nullable=False),
        sa.Column("concept_id", sa.String(length=200), nullable=False),
        sa.Column("source_page_id", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "prerequisite_id <> concept_id",
            name="ck_concept_edges_distinct",
        ),
        sa.ForeignKeyConstraint(
            ["source_page_id"],
            ["wiki_pages.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_page_id",
            "prerequisite_id",
            "concept_id",
            name="uq_concept_edges_page_pair",
        ),
    )
    op.create_index("ix_concept_edges_concept_id", "concept_edges", ["concept_id"])
    op.create_index(
        "ix_concept_edges_prerequisite_id",
        "concept_edges",
        ["prerequisite_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_concept_edges_prerequisite_id", table_name="concept_edges")
    op.drop_index("ix_concept_edges_concept_id", table_name="concept_edges")
    op.drop_table("concept_edges")
    op.drop_index("ix_concept_mastery_user_course", table_name="concept_mastery")
    op.drop_table("concept_mastery")
