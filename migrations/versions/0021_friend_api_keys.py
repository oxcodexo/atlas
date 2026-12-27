"""Add friend API keys stored as hashes.

Revision ID: 0021_friend_api_keys
Revises: 0020_review_item_withdrawn
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from atlas.scopes import COURSE_CODES

revision: str = "0021_friend_api_keys"
down_revision: str | None = "0020_review_item_withdrawn"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    course_list = ", ".join(f'"{course}"' for course in COURSE_CODES)
    op.create_table(
        "friend_api_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "course_scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(btrim(label)) > 0",
            name="ck_friend_api_keys_label",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(course_scopes) = 'array' "
            "AND jsonb_array_length(course_scopes) > 0 "
            f"AND course_scopes <@ '[{course_list}]'::jsonb",
            name="ck_friend_api_keys_course_scopes",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_friend_api_keys_token_hash",
        "friend_api_keys",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_friend_api_keys_created_at",
        "friend_api_keys",
        ["created_at"],
    )
    op.create_index(
        "ix_friend_api_keys_revoked_at",
        "friend_api_keys",
        ["revoked_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_friend_api_keys_revoked_at", table_name="friend_api_keys")
    op.drop_index("ix_friend_api_keys_created_at", table_name="friend_api_keys")
    op.drop_index("ix_friend_api_keys_token_hash", table_name="friend_api_keys")
    op.drop_table("friend_api_keys")
