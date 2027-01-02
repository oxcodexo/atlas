"""Relational models owned by the study service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from atlas.language import DEFAULT_LANGUAGE
from atlas.scopes import COURSE_CODES, MCP_TOKEN_SCOPES


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("language IN ('en', 'fr')", name="ck_users_language"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    language: Mapped[str] = mapped_column(
        String(2),
        default=DEFAULT_LANGUAGE,
        server_default=DEFAULT_LANGUAGE,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class McpToken(Base):
    """One bearer token per stored MCP scope, stored as a SHA-256 hash.

    The ``owner`` row is the single internal token covering all path scopes.
    Legacy per-scope rows remain accepted for backward compatibility.
    """

    __tablename__ = "mcp_tokens"
    __table_args__ = (
        CheckConstraint(
            "scope IN (" + ", ".join(f"'{scope}'" for scope in MCP_TOKEN_SCOPES) + ")",
            name="ck_mcp_tokens_scope",
        ),
    )

    scope: Mapped[str] = mapped_column(String(16), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FriendApiKey(Base):
    """A read-only bearer credential shared with one friend or agent.

    The plaintext secret is shown once at creation and only its SHA-256 hash is
    stored. Course scopes are an explicit snapshot of course codes.
    """

    __tablename__ = "friend_api_keys"
    __table_args__ = (
        CheckConstraint(
            "char_length(btrim(label)) > 0",
            name="ck_friend_api_keys_label",
        ),
        CheckConstraint(
            "jsonb_typeof(course_scopes) = 'array' "
            "AND jsonb_array_length(course_scopes) > 0 "
            "AND course_scopes <@ '[\"" + '", "'.join(COURSE_CODES) + "\"]'::jsonb",
            name="ck_friend_api_keys_course_scopes",
        ),
        Index("ix_friend_api_keys_token_hash", "token_hash", unique=True),
        Index("ix_friend_api_keys_created_at", "created_at"),
        Index("ix_friend_api_keys_revoked_at", "revoked_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    label: Mapped[str] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    course_scopes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OAuthClient(Base):
    """A client of the friend MCP authorization server."""

    __tablename__ = "oauth_clients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[str] = mapped_column(String(512), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    # "manual", "dcr" (dynamic registration), or "cimd" (metadata document URL)
    registration: Mapped[str] = mapped_column(String(8), default="manual", server_default="manual")
    redirect_uris: Mapped[list[str]] = mapped_column(JSONB)
    secret_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class OAuthGrant(Base):
    """One connection: a client authorized against a friend key."""

    __tablename__ = "oauth_grants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("oauth_clients.id", ondelete="CASCADE"), index=True
    )
    friend_key_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("friend_api_keys.id", ondelete="CASCADE"), index=True
    )
    course_scopes: Mapped[list[str]] = mapped_column(JSONB)
    resource: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OAuthAuthorizationCode(Base):
    __tablename__ = "oauth_authorization_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("oauth_clients.id", ondelete="CASCADE"), index=True
    )
    friend_key_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("friend_api_keys.id", ondelete="CASCADE"), index=True
    )
    redirect_uri: Mapped[str] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(Text)
    code_challenge: Mapped[str] = mapped_column(String(128))
    course_scopes: Mapped[list[str]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    grant_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("oauth_grants.id", ondelete="SET NULL"), nullable=True
    )


class OAuthAccessToken(Base):
    __tablename__ = "oauth_access_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("oauth_grants.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OAuthRefreshToken(Base):
    """One link in a connection's refresh-token chain; used links are kept."""

    __tablename__ = "oauth_refresh_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("oauth_grants.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_user_ip_time", "username", "ip_address", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64))
    ip_address: Mapped[str] = mapped_column(String(64))
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_run_after", "status", "run_after"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stage: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        Index("ix_sources_sha256", "sha256"),
        UniqueConstraint("document_id", "version", name="uq_sources_document_version"),
        Index("ix_sources_course_status", "course", "status"),
        Index("ix_sources_document_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    course: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))
    sensitivity: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    storage_path: Mapped[str] = mapped_column(String(500))
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ingest_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    trashed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SourceBatch(Base):
    """One durable multi-file source import batch."""

    __tablename__ = "source_batches"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    default_course: Mapped[str] = mapped_column(String(16))
    default_sensitivity: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class SourceBatchItem(Base):
    """One file row in a source import batch.

    Validation and duplicate failures are recorded on the row without creating
    a ``Source``. Valid files link to the durable source and its ingest job.
    """

    __tablename__ = "source_batch_items"
    __table_args__ = (
        UniqueConstraint(
            "batch_id",
            "position",
            name="uq_source_batch_items_batch_position",
        ),
        Index("ix_source_batch_items_batch_id", "batch_id"),
        Index("ix_source_batch_items_source_id", "source_id"),
        Index("ix_source_batch_items_duplicate_source_id", "duplicate_source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_batches.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(String(300))
    course: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(16))
    sensitivity: Mapped[str] = mapped_column(String(16))
    media_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    duplicate_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    duplicate_decision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    duplicate_decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class SourcePage(Base):
    __tablename__ = "source_pages"
    __table_args__ = (
        UniqueConstraint("source_id", "page_number", name="uq_source_pages_source_page"),
        Index("ix_source_pages_source_id", "source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(Integer)
    engine: Mapped[str] = mapped_column(String(16), default="docling")
    markdown: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text, default="")
    quality_score: Mapped[float] = mapped_column(Float, default=0.0)
    quality_status: Mapped[str] = mapped_column(String(16), default="failed")
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)
    width: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)
    blocks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("source_page_id", "chunk_index", name="uq_chunks_page_index"),
        UniqueConstraint("source_page_id", "content_hash", name="uq_chunks_page_hash"),
        Index("ix_chunks_source_id", "source_id"),
        Index("ix_chunks_source_page_id", "source_page_id"),
        Index("ix_chunks_tsv_french", "tsv_french", postgresql_using="gin"),
        Index("ix_chunks_tsv_english", "tsv_english", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    source_page_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_pages.id", ondelete="CASCADE")
    )
    page_number: Mapped[int] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    token_count: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list[float]] = mapped_column(JSONB, default=list)
    tsv_french: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('french', text)", persisted=True),
        nullable=False,
    )
    tsv_english: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', text)", persisted=True),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class EmbeddingCache(Base):
    """Provider embeddings keyed by content hash and model.

    Re-indexing unchanged text never calls 9Router again, and the same vector
    can be shared by identical chunks or pages in different sources.
    """

    __tablename__ = "embedding_cache"
    __table_args__ = (Index("ix_embedding_cache_model", "model"),)

    content_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    embedding: Mapped[list[float]] = mapped_column(Vector())
    dimension: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ChunkEmbedding(Base):
    """One chunk vector per embedding model.

    Keeping a row per model lets a re-embed job build the new index while the
    previous model remains queryable.
    """

    __tablename__ = "chunk_embeddings"
    __table_args__ = (Index("ix_chunk_embeddings_model", "model"),)

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector())
    dimension: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class WikiPage(Base):
    """Rebuildable database mirror of one Markdown wiki page."""

    __tablename__ = "wiki_pages"
    __table_args__ = (
        UniqueConstraint("path", name="uq_wiki_pages_path"),
        Index("ix_wiki_pages_course_type_status", "course", "type", "status"),
        Index("ix_wiki_pages_tsv_french", "tsv_french", postgresql_using="gin"),
        Index("ix_wiki_pages_tsv_english", "tsv_english", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    course: Mapped[str] = mapped_column(String(16))
    type: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    origin: Mapped[str] = mapped_column(String(16))
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16))
    path: Mapped[str] = mapped_column(String(500))
    content_hash: Mapped[str] = mapped_column(String(64))
    body: Mapped[str] = mapped_column(Text, default="")
    frontmatter: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), onupdate=utcnow
    )
    tsv_french: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('french', title || ' ' || body)", persisted=True),
        nullable=False,
    )
    tsv_english: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', title || ' ' || body)", persisted=True),
        nullable=False,
    )


class WikiPageEmbedding(Base):
    """One approved wiki page vector per embedding model."""

    __tablename__ = "wiki_page_embeddings"
    __table_args__ = (Index("ix_wiki_page_embeddings_model", "model"),)

    page_id: Mapped[str] = mapped_column(
        ForeignKey("wiki_pages.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector())
    dimension: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class WikiLink(Base):
    """Page-to-page links extracted from Markdown bodies."""

    __tablename__ = "wiki_links"
    __table_args__ = (
        UniqueConstraint("page_id", "target", "kind", name="uq_wiki_links_page_target"),
        Index("ix_wiki_links_page_id", "page_id"),
        Index("ix_wiki_links_target_page_id", "target_page_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    page_id: Mapped[str] = mapped_column(
        ForeignKey("wiki_pages.id", ondelete="CASCADE"), index=True
    )
    target: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(16), default="wiki")
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    target_page_id: Mapped[str | None] = mapped_column(String(200), nullable=True)


class WikiEvidence(Base):
    """Evidence referenced by a page's ``sources`` frontmatter list."""

    __tablename__ = "wiki_evidence"
    __table_args__ = (
        UniqueConstraint("page_id", "position", name="uq_wiki_evidence_page_position"),
        Index("ix_wiki_evidence_page_id", "page_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    page_id: Mapped[str] = mapped_column(
        ForeignKey("wiki_pages.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    source_ref: Mapped[str] = mapped_column(String(200))
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quote: Mapped[str] = mapped_column(Text, default="")
    bbox: Mapped[list[float]] = mapped_column(JSONB, default=list)


class ReviewItem(Base):
    """One queued human decision on a wiki page, quiz item, or exam simulation."""

    __tablename__ = "review_items"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('wiki_page', 'quiz_item', 'short_answer_grade', 'exam_simulation')",
            name="ck_review_items_kind",
        ),
        CheckConstraint(
            "tier IN ('normal', 'exam-critical')",
            name="ck_review_items_tier",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'changes_requested', 'withdrawn')",
            name="ck_review_items_status",
        ),
        Index("ix_review_items_status_tier_created", "status", "tier", "created_at"),
        Index("ix_review_items_course_status", "course", "status"),
        Index("ix_review_items_target", "kind", "target_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(200))
    course: Mapped[str] = mapped_column(String(16))
    tier: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    title: Mapped[str] = mapped_column(String(300))
    requester: Mapped[str] = mapped_column(String(64))
    assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_content: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    base_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class Quiz(Base):
    """One generated quiz grounded in approved wiki pages or registered exercises."""

    __tablename__ = "quizzes"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('multiple_choice', 'numeric', 'short_answer', 'code')",
            name="ck_quizzes_mode",
        ),
        CheckConstraint(
            "status IN ('generating', 'approved', 'pending_review', 'failed')",
            name="ck_quizzes_status",
        ),
        CheckConstraint(
            "tier IN ('normal', 'exam-critical')",
            name="ck_quizzes_tier",
        ),
        Index("ix_quizzes_course_status", "course", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    course: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300), default="")
    mode: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), default="generating")
    tier: Mapped[str] = mapped_column(String(16), default="normal")
    difficulty: Mapped[str] = mapped_column(String(16), default="mixed")
    language: Mapped[str] = mapped_column(String(2), default="en")
    language_source: Mapped[str] = mapped_column(String(16), default="ui")
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(16), default="official")
    concept_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    items: Mapped[list[QuizItem]] = relationship(
        back_populates="quiz",
        cascade="all, delete-orphan",
        order_by="QuizItem.position",
    )


class QuizItem(Base):
    """One validated multiple-choice, numeric, short-answer, or code item."""

    __tablename__ = "quiz_items"
    __table_args__ = (
        CheckConstraint(
            "mode IN ('multiple_choice', 'numeric', 'short_answer', 'code')",
            name="ck_quiz_items_mode",
        ),
        CheckConstraint(
            "mode <> 'code' OR (length(btrim(coalesce(answer_key ->> 'exercise_id', ''))) > 0)",
            name="ck_quiz_items_code_exercise",
        ),
        CheckConstraint(
            "mode <> 'short_answer' OR ("
            "jsonb_typeof(answer_key -> 'rubric') = 'array' AND "
            "jsonb_array_length(answer_key -> 'rubric') > 0 AND "
            "length(btrim(coalesce(answer_key ->> 'reference_answer', ''))) > 0"
            ")",
            name="ck_quiz_items_short_answer_rubric",
        ),
        CheckConstraint(
            "mode <> 'short_answer' OR jsonb_array_length(citations) > 0",
            name="ck_quiz_items_short_answer_evidence",
        ),
        CheckConstraint(
            "status IN ('approved', 'pending_review', 'rejected')",
            name="ck_quiz_items_status",
        ),
        UniqueConstraint("quiz_id", "position", name="uq_quiz_items_quiz_position"),
        Index("ix_quiz_items_quiz_id", "quiz_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quiz_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("quizzes.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(32))
    prompt: Mapped[str] = mapped_column(Text)
    choices: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    answer_key: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    rationale: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str] = mapped_column(String(16))
    concept_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="approved")
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )

    quiz: Mapped[Quiz] = relationship(back_populates="items")


class QuizAttempt(Base):
    """One self-contained student submission to a generated quiz."""

    __tablename__ = "quiz_attempts"
    __table_args__ = (
        CheckConstraint("score >= 0 AND score <= 1", name="ck_quiz_attempts_score"),
        CheckConstraint("item_count >= 1", name="ck_quiz_attempts_item_count"),
        CheckConstraint("duration_seconds >= 0", name="ck_quiz_attempts_duration"),
        Index("ix_quiz_attempts_quiz_submitted", "quiz_id", "submitted_at"),
        Index("ix_quiz_attempts_user_submitted", "user_id", "submitted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quiz_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quizzes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    course: Mapped[str] = mapped_column(String(16), default="")
    quiz_title: Mapped[str] = mapped_column(String(300), default="")
    tier: Mapped[str] = mapped_column(String(16), default="normal")
    difficulty: Mapped[str] = mapped_column(String(16), default="mixed")
    quiz_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    mode: Mapped[str] = mapped_column(String(32))
    score: Mapped[float] = mapped_column(Float)
    correct_count: Mapped[int] = mapped_column(Integer)
    item_count: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    item_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    concept_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=True)
    origin: Mapped[str] = mapped_column(String(16), default="official")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class QuizProgress(Base):
    """Durable in-progress state for one quiz and one student."""

    __tablename__ = "quiz_progress"
    __table_args__ = (
        UniqueConstraint("quiz_id", "user_id", name="uq_quiz_progress_quiz_user"),
        Index("ix_quiz_progress_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    current_item_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class ConceptMastery(Base):
    """Beta posterior over one concept for one user."""

    __tablename__ = "concept_mastery"
    __table_args__ = (
        UniqueConstraint("user_id", "concept_id", name="uq_concept_mastery_user_concept"),
        CheckConstraint("alpha > 0 AND beta > 0", name="ck_concept_mastery_positive"),
        Index("ix_concept_mastery_user_course", "user_id", "course"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    concept_id: Mapped[str] = mapped_column(String(200))
    course: Mapped[str] = mapped_column(String(16))
    alpha: Mapped[float] = mapped_column(Float, default=2.0, server_default="2.0")
    beta: Mapped[float] = mapped_column(Float, default=2.0, server_default="2.0")
    last_evidence_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )


class ConceptEdge(Base):
    """A prerequisite edge declared by a wiki concept page.

    Mastery is deliberately not propagated along these edges; they only drive
    the prerequisite display on the progress views.
    """

    __tablename__ = "concept_edges"
    __table_args__ = (
        UniqueConstraint(
            "source_page_id",
            "prerequisite_id",
            name="uq_concept_edges_page_pair",
        ),
        CheckConstraint("prerequisite_id <> source_page_id", name="ck_concept_edges_distinct"),
        Index("ix_concept_edges_source_page_id", "source_page_id"),
        Index("ix_concept_edges_prerequisite_id", "prerequisite_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    course: Mapped[str] = mapped_column(String(16))
    prerequisite_id: Mapped[str] = mapped_column(String(200))
    source_page_id: Mapped[str] = mapped_column(ForeignKey("wiki_pages.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class AuditLog(Base):
    """Local audit trail for reviews, agent writes, and model calls."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_created_at", "created_at"),
        Index("ix_audit_log_actor", "actor"),
        Index("ix_audit_log_target", "target_type", "target_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(200))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class BackupRun(Base):
    """One scheduled or manual backup attempt."""

    __tablename__ = "backup_runs"
    __table_args__ = (
        Index("ix_backup_runs_created_at", "created_at"),
        Index("ix_backup_runs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    trigger: Mapped[str] = mapped_column(String(16), default="scheduled")
    status: Mapped[str] = mapped_column(String(16), default="running")
    snapshot_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    database_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    wiki_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sources_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    config_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pruned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RestoreTest(Base):
    """A non-destructive restore rehearsal against the latest backup."""

    __tablename__ = "restore_tests"
    __table_args__ = (Index("ix_restore_tests_created_at", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    backup_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("backup_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="running")
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UsageEvent(Base):
    """Token and latency accounting for one model call."""

    __tablename__ = "usage_events"
    __table_args__ = (
        Index("ix_usage_events_created_at", "created_at"),
        Index("ix_usage_events_task", "task"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    task: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(200))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 6), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )
    version: Mapped[str] = mapped_column(String(32), default="0.1.0")


class DoctorRun(Base):
    __tablename__ = "doctor_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    status: Mapped[str] = mapped_column(String(16))
    chat_model: Mapped[str] = mapped_column(String(200))
    embedding_model: Mapped[str] = mapped_column(String(200))
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )


class SystemConfig(Base):
    __tablename__ = "system_config"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
