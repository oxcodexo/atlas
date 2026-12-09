"""Small helpers shared by authenticated API routes."""

from __future__ import annotations

import logging

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from atlas.embeddings import EmbeddingService
from atlas.models import AuthSession, User

logger = logging.getLogger("atlas.api.common")


async def actor_name(db: AsyncSession, session: AuthSession) -> str:
    user = await db.get(User, session.user_id)
    return user.username if user is not None else f"user-{session.user_id}"


async def refresh_embedding(
    request: Request,
    db: AsyncSession,
    page_id: str,
) -> None:
    embedding: EmbeddingService = request.app.state.embedding
    try:
        await embedding.index_page(db, page_id)
    except Exception:
        logger.exception("wiki page embedding failed", extra={"page_id": page_id})
        await embedding.queue_missing_after_failure(db)
