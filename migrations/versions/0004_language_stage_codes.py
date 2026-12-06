"""Per-user language and stable job stage codes.

Revision ID: 0004_language_stage_codes
Revises: 0003_sources_ingestion
Create Date: 2026-12-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_language_stage_codes"
down_revision: str | None = "0003_sources_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STAGE_CODES = {
    "En attente": "queued",
    "Préparation": "preparing",
    "Conversion Docling": "converting",
    "Repli LlamaParse": "fallback",
    "Enregistrement des pages": "saving_pages",
    "Terminé": "done",
    "Source archivée": "archived",
    "Nouvel essai programmé": "retry_scheduled",
}
LEGACY_STAGES = {code: legacy for legacy, code in STAGE_CODES.items()}


def _set_stage(stage: str, replacement: str) -> None:
    op.execute(
        sa.text("UPDATE jobs SET stage = :replacement WHERE stage = :stage").bindparams(
            stage=stage,
            replacement=replacement,
        )
    )


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("language", sa.String(length=2), server_default="en", nullable=False),
    )
    op.create_check_constraint("ck_users_language", "users", "language IN ('en', 'fr')")

    for legacy, code in STAGE_CODES.items():
        _set_stage(legacy, code)


def downgrade() -> None:
    for code, legacy in LEGACY_STAGES.items():
        _set_stage(code, legacy)

    op.drop_constraint("ck_users_language", "users", type_="check")
    op.drop_column("users", "language")
