"""Allow review items to be withdrawn when their wiki page is deleted.

Revision ID: 0020_review_item_withdrawn
Revises: 0019_source_trash_lifecycle
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_review_item_withdrawn"
down_revision: str | None = "0019_source_trash_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_review_items_status", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_items_status",
        "review_items",
        "status IN ('pending', 'approved', 'rejected', 'changes_requested', 'withdrawn')",
    )


def downgrade() -> None:
    # A withdrawn review item represents a closed, non-approved decision. Map
    # it to rejected (and normalise any withdrawn decision marker) so the
    # narrower pre-0020 constraint can be restored without losing history or
    # failing on existing rows.
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE review_items
            SET status = 'rejected',
                decision = 'rejected',
                decided_at = COALESCE(decided_at, now()),
                updated_at = now()
            WHERE status = 'withdrawn'
            """
        )
    )
    op.drop_constraint("ck_review_items_status", "review_items", type_="check")
    op.create_check_constraint(
        "ck_review_items_status",
        "review_items",
        "status IN ('pending', 'approved', 'rejected', 'changes_requested')",
    )
