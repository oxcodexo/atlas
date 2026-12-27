"""Add OAuth clients, grants, authorization codes, and access tokens.

Revision ID: 0022_oauth_server
Revises: 0021_friend_api_keys
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022_oauth_server"
down_revision: str | None = "0021_friend_api_keys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _fk(name: str, target: str, *, nullable: bool = False, on_delete: str = "CASCADE") -> Any:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(target, ondelete=on_delete), nullable=nullable)


def _time(name: str, *, nullable: bool = False, now: bool = False) -> Any:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if now else None,
    )


def upgrade() -> None:
    op.create_table(
        "oauth_clients",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("client_id", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("redirect_uris", postgresql.JSONB(), nullable=False),
        sa.Column("secret_hash", sa.String(64), nullable=True),
        _time("created_at", now=True),
    )
    op.create_table(
        "oauth_grants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _fk("client_id", "oauth_clients.id"),
        _fk("friend_key_id", "friend_api_keys.id"),
        sa.Column("course_scopes", postgresql.JSONB(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        _time("created_at", now=True),
        _time("last_used_at", nullable=True),
        _time("revoked_at", nullable=True),
    )
    op.create_table(
        "oauth_authorization_codes",
        sa.Column("code_hash", sa.String(64), primary_key=True),
        _fk("client_id", "oauth_clients.id"),
        _fk("friend_key_id", "friend_api_keys.id"),
        sa.Column("redirect_uri", sa.Text(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.Column("code_challenge", sa.String(128), nullable=False),
        sa.Column("course_scopes", postgresql.JSONB(), nullable=False),
        _time("expires_at"),
        _time("used_at", nullable=True),
        _fk("grant_id", "oauth_grants.id", nullable=True, on_delete="SET NULL"),
    )
    op.create_table(
        "oauth_access_tokens",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        _fk("grant_id", "oauth_grants.id"),
        _time("expires_at"),
    )
    for table, column in (
        ("oauth_grants", "client_id"),
        ("oauth_grants", "friend_key_id"),
        ("oauth_authorization_codes", "client_id"),
        ("oauth_authorization_codes", "friend_key_id"),
        ("oauth_access_tokens", "grant_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table in (
        "oauth_access_tokens",
        "oauth_authorization_codes",
        "oauth_grants",
        "oauth_clients",
    ):
        op.drop_table(table)
