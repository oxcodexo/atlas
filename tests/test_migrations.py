from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import REPO_ROOT, TEST_SECRET


def _alembic(database_url: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=REPO_ROOT,
        env={
            **os.environ,
            "ATLAS_DATABASE_URL": database_url,
            "ATLAS_SECRET_KEY": TEST_SECRET,
            "ATLAS_ENVIRONMENT": "test",
        },
        check=False,
        capture_output=True,
        text=True,
    )


async def test_migrations_are_idempotent_and_record_the_revision(postgres_url: str) -> None:
    first = _alembic(postgres_url, "upgrade", "head")
    assert first.returncode == 0, first.stderr

    second = _alembic(postgres_url, "upgrade", "head")
    assert second.returncode == 0, second.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            tables = set(
                (
                    await connection.execute(
                        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                    )
                ).scalars()
            )
            vector = await connection.scalar(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            )
    finally:
        await engine.dispose()

    assert revision == "0025_internal_mcp_token"
    assert vector == "vector"
    assert {
        "users",
        "auth_sessions",
        "login_attempts",
        "mcp_tokens",
        "friend_api_keys",
        "jobs",
        "worker_heartbeats",
        "doctor_runs",
        "system_config",
        "sources",
        "source_pages",
        "source_batches",
        "source_batch_items",
        "chunks",
        "wiki_pages",
        "wiki_links",
        "wiki_evidence",
        "embedding_cache",
        "chunk_embeddings",
        "wiki_page_embeddings",
        "review_items",
        "quizzes",
        "quiz_items",
        "quiz_progress",
        "quiz_attempts",
        "concept_mastery",
        "concept_edges",
        "audit_log",
    } <= tables


async def test_a_fresh_database_can_run_the_whole_migration_chain(postgres_url: str) -> None:
    # The session database is already migrated; downgrade and re-upgrade prove
    # the chain works from a clean schema, not only from a pre-seeded volume.
    down = _alembic(postgres_url, "downgrade", "base")
    assert down.returncode == 0, down.stderr
    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        await engine.dispose()
    assert revision == "0025_internal_mcp_token"


async def test_trash_migration_groups_archived_documents_and_infers_safe_states(
    postgres_url: str,
) -> None:
    down = _alembic(postgres_url, "downgrade", "0018_batch_duplicate_versions")
    assert down.returncode == 0, down.stderr

    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    doc_c = uuid.uuid4()
    doc_d = uuid.uuid4()
    a1, a2 = uuid.uuid4(), uuid.uuid4()
    b1 = uuid.uuid4()
    c1 = uuid.uuid4()
    d1 = uuid.uuid4()
    page_a1 = uuid.uuid4()
    page_d1 = uuid.uuid4()
    old_a_job, running_a_job = uuid.uuid4(), uuid.uuid4()
    b_job = uuid.uuid4()
    c_job = uuid.uuid4()
    a_trashed_at = datetime(2026, 12, 10, 12, tzinfo=UTC)

    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO sources (id, document_id, course, kind, sensitivity, "
                    "title, filename, media_type, sha256, size_bytes, version, status, "
                    "storage_path, archived_at, created_at) VALUES "
                    "(:a1, :doc_a, 'ada', 'slides', 'course', 'Archived doc', "
                    "'doc.pdf', 'application/pdf', :sha256_a1, 10, 1, 'archived', "
                    "'files/doc.pdf', :trashed_at, '2026-12-01T00:00:00+00:00'), "
                    "(:a2, :doc_a, 'ada', 'slides', 'course', 'Archived doc', "
                    "'doc.pdf', 'application/pdf', :sha256_a2, 11, 2, 'ready', "
                    "'files/doc.pdf', NULL, '2026-12-05T00:00:00+00:00'), "
                    "(:b1, :doc_b, 'euler', 'td', 'course', 'Legacy doc', "
                    "'legacy.docx', 'application/octet-stream', :sha256_b1, 12, 1, "
                    "'archived', 'files/legacy.docx', NULL, '2026-12-03T00:00:00+00:00'), "
                    "(:c1, :doc_c, 'turing', 'exam', 'course', 'Active doc', "
                    "'active.pdf', 'application/pdf', :sha256_c1, 13, 1, 'ready', "
                    "'files/active.pdf', NULL, '2026-12-04T00:00:00+00:00'), "
                    "(:d1, :doc_d, 'ada', 'slides', 'course', 'Archived latest doc', "
                    "'latest.pdf', 'application/pdf', :sha256_d1, 14, 1, 'archived', "
                    "'files/latest.pdf', NULL, '2026-12-06T00:00:00+00:00')"
                ),
                {
                    "a1": a1,
                    "a2": a2,
                    "b1": b1,
                    "c1": c1,
                    "d1": d1,
                    "doc_a": doc_a,
                    "doc_b": doc_b,
                    "doc_c": doc_c,
                    "doc_d": doc_d,
                    "sha256_a1": "a" * 64,
                    "sha256_a2": "b" * 64,
                    "sha256_b1": "c" * 64,
                    "sha256_c1": "d" * 64,
                    "sha256_d1": "e" * 64,
                    "trashed_at": a_trashed_at,
                },
            )
            await connection.execute(
                text(
                    "INSERT INTO source_pages (id, source_id, page_number, engine, "
                    "markdown, text, quality_score, quality_status, blocks) VALUES "
                    "(:id, :source_id, 1, 'docling', 'Archived page', 'Archived page', "
                    "0.9, 'pass', '[]'::jsonb), "
                    "(:d_id, :d_source_id, 1, 'docling', 'Latest archived page', "
                    "'Latest archived page', 0.9, 'pass', '[]'::jsonb)"
                ),
                {
                    "id": page_a1,
                    "source_id": a1,
                    "d_id": page_d1,
                    "d_source_id": d1,
                },
            )
            await connection.execute(
                text(
                    "INSERT INTO jobs (id, kind, payload, status, stage) VALUES "
                    "(:old_a_job, 'source.ingest', CAST(:old_a_payload AS jsonb), "
                    "'running', 'converting'), "
                    "(:running_a_job, 'source.ingest', CAST(:running_a_payload AS jsonb), "
                    "'queued', 'queued'), "
                    "(:b_job, 'source.ingest', CAST(:b_payload AS jsonb), 'queued', 'queued'), "
                    "(:c_job, 'source.ingest', CAST(:c_payload AS jsonb), 'queued', 'queued')"
                ),
                {
                    "old_a_job": old_a_job,
                    "running_a_job": running_a_job,
                    "b_job": b_job,
                    "c_job": c_job,
                    "old_a_payload": json.dumps({"source_id": str(a1)}),
                    "running_a_payload": json.dumps({"source_id": str(a2)}),
                    "b_payload": json.dumps({"source_id": str(b1)}),
                    "c_payload": json.dumps({"source_id": str(c1)}),
                },
            )
    finally:
        await engine.dispose()

    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            sources = {
                row["id"]: row
                for row in (
                    await connection.execute(
                        text("SELECT id, status, trashed_at FROM sources ORDER BY version")
                    )
                )
                .mappings()
                .all()
            }
            jobs = {
                row["id"]: row
                for row in (
                    await connection.execute(
                        text("SELECT id, status, stage, finished_at FROM jobs")
                    )
                )
                .mappings()
                .all()
            }
            columns = set(
                (
                    await connection.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'sources'"
                        )
                    )
                ).scalars()
            )
    finally:
        await engine.dispose()

    assert sources[a1]["trashed_at"] is not None
    assert sources[a2]["trashed_at"] is not None
    assert str(sources[a1]["trashed_at"]) == str(sources[a2]["trashed_at"])
    assert str(sources[a1]["trashed_at"]).startswith("2026-12-10")
    # Archived versions recover as superseded when a newer version exists, as
    # ready when the latest version has pages, and queued otherwise; the
    # non-archived version keeps its own lifecycle state.
    assert sources[a1]["status"] == "superseded"
    assert sources[a2]["status"] == "ready"
    assert sources[b1]["trashed_at"] is not None
    assert sources[b1]["status"] == "queued"
    assert sources[c1]["trashed_at"] is None
    assert sources[c1]["status"] == "ready"
    assert sources[d1]["trashed_at"] is not None
    assert str(sources[d1]["trashed_at"]).startswith("2026-12-06")
    assert sources[d1]["status"] == "ready"
    assert "archived_at" not in columns
    assert jobs[old_a_job]["status"] == "cancelled"
    assert jobs[old_a_job]["stage"] == "cancelled"
    assert jobs[old_a_job]["finished_at"] is not None
    assert jobs[running_a_job]["status"] == "cancelled"
    assert jobs[b_job]["status"] == "cancelled"
    assert jobs[c_job]["status"] == "queued"

    # Downgrading restores the archived column for trashed rows so the
    # migration is reversible for rollback.
    rollback = _alembic(postgres_url, "downgrade", "0018_batch_duplicate_versions")
    assert rollback.returncode == 0, rollback.stderr
    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            downgraded = {
                row["id"]: row
                for row in (
                    await connection.execute(text("SELECT id, status, archived_at FROM sources"))
                )
                .mappings()
                .all()
            }
            columns = set(
                (
                    await connection.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'sources'"
                        )
                    )
                ).scalars()
            )
    finally:
        await engine.dispose()
    assert "trashed_at" not in columns
    assert downgraded[a1]["status"] == "archived"
    assert downgraded[a2]["status"] == "archived"
    assert downgraded[a1]["archived_at"] is not None
    assert downgraded[a2]["archived_at"] is not None
    assert downgraded[b1]["status"] == "archived"
    assert downgraded[c1]["archived_at"] is None
    assert downgraded[d1]["status"] == "archived"
    assert downgraded[d1]["archived_at"] is not None

    restore = _alembic(postgres_url, "upgrade", "head")
    assert restore.returncode == 0, restore.stderr


async def test_chunk_migration_backfills_existing_source_pages(postgres_url: str) -> None:
    down = _alembic(postgres_url, "downgrade", "0004_language_stage_codes")
    assert down.returncode == 0, down.stderr

    source_id = uuid.uuid4()
    page_id = uuid.uuid4()
    page_text = "La récursivité est une technique fondamentale en programmation."
    blocks = [
        {
            "kind": "text",
            "text": page_text,
            "markdown": page_text,
            "bbox": [0.1, 0.2, 0.8, 0.4],
        }
    ]
    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO sources (id, document_id, course, kind, sensitivity, "
                    "title, filename, media_type, sha256, size_bytes, version, status, "
                    "storage_path) VALUES (:id, :document_id, 'ada', 'slides', 'course', "
                    "'Backfill', 'ada.pdf', 'application/pdf', :sha256, 1, 1, 'ready', "
                    "'files/ada.pdf')"
                ),
                {
                    "id": source_id,
                    "document_id": uuid.uuid4(),
                    "sha256": "d" * 64,
                },
            )
            await connection.execute(
                text(
                    "INSERT INTO source_pages (id, source_id, page_number, engine, "
                    "markdown, text, quality_score, quality_status, blocks) VALUES "
                    "(:id, :source_id, 1, 'docling', :markdown, :text, 0.9, 'pass', "
                    "CAST(:blocks AS jsonb))"
                ),
                {
                    "id": page_id,
                    "source_id": source_id,
                    "markdown": page_text,
                    "text": page_text,
                    "blocks": json.dumps(blocks),
                },
            )
    finally:
        await engine.dispose()

    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            row = (
                (
                    await connection.execute(
                        text(
                            "SELECT source_id, source_page_id, page_number, text, bbox FROM chunks"
                        )
                    )
                )
                .mappings()
                .one()
            )
            matched = await connection.scalar(
                text(
                    "SELECT count(*) FROM chunks WHERE tsv_french "
                    "@@ to_tsquery('french', 'récursivité')"
                )
            )
    finally:
        await engine.dispose()

    assert row["source_id"] == source_id
    assert row["source_page_id"] == page_id
    assert row["page_number"] == 1
    assert row["text"] == page_text
    assert row["bbox"] == [0.1, 0.2, 0.8, 0.4]
    assert matched == 1


async def test_legacy_job_stages_are_backfilled_and_unknown_values_survive(
    postgres_url: str,
) -> None:
    down = _alembic(postgres_url, "downgrade", "0003_sources_ingestion")
    assert down.returncode == 0, down.stderr

    legacy_stages = [
        "En attente",
        "Préparation",
        "Conversion Docling",
        "Repli LlamaParse",
        "Enregistrement des pages",
        "Terminé",
        "Source archivée",
        "Nouvel essai programmé",
        "Legacy inconnu",
    ]
    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            for stage in legacy_stages:
                await connection.execute(
                    text("INSERT INTO jobs (id, kind, stage) VALUES (:id, 'noop', :stage)"),
                    {"id": uuid.uuid4(), "stage": stage},
                )
    finally:
        await engine.dispose()

    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            stages = set((await connection.execute(text("SELECT stage FROM jobs"))).scalars())
            await connection.execute(
                text("INSERT INTO users (username, password_hash) VALUES ('legacy-user', 'x')")
            )
            language = await connection.scalar(
                text("SELECT language FROM users WHERE username = 'legacy-user'")
            )
            constraint = await connection.scalar(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'ck_users_language'"
                )
            )
    finally:
        await engine.dispose()

    assert stages == {
        "queued",
        "preparing",
        "converting",
        "fallback",
        "saving_pages",
        "done",
        "archived",
        "retry_scheduled",
        "Legacy inconnu",
    }
    assert language == "en"
    assert constraint is not None
    assert "language" in constraint
    assert "'en'" in constraint
    assert "'fr'" in constraint


async def test_withdrawn_review_items_downgrade_to_rejected(postgres_url: str) -> None:
    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    withdrawn_id = uuid.uuid4()
    plain_id = uuid.uuid4()
    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO review_items (id, kind, target_id, course, tier, "
                    "status, title, requester, decision, decided_by, decided_at, "
                    "proposed_content) VALUES "
                    "(:withdrawn_id, 'wiki_page', 'ada.note.deleted', 'ada', 'normal', "
                    "'withdrawn', 'Deleted note', 'student', NULL, 'student', "
                    "now(), '{}'::jsonb), "
                    "(:plain_id, 'wiki_page', 'ada.note.current', 'ada', 'normal', "
                    "'pending', 'Current note', 'student', NULL, NULL, NULL, "
                    "'{}'::jsonb)"
                ),
                {"withdrawn_id": withdrawn_id, "plain_id": plain_id},
            )
    finally:
        await engine.dispose()

    down = _alembic(postgres_url, "downgrade", "0019_source_trash_lifecycle")
    assert down.returncode == 0, down.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            rows = {
                row["id"]: row
                for row in (
                    await connection.execute(
                        text(
                            "SELECT id, status, decision, decided_by, decided_at FROM review_items"
                        )
                    )
                )
                .mappings()
                .all()
            }
            constraint = await connection.scalar(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'ck_review_items_status'"
                )
            )
    finally:
        await engine.dispose()

    assert rows[withdrawn_id]["status"] == "rejected"
    assert rows[withdrawn_id]["decision"] == "rejected"
    assert rows[withdrawn_id]["decided_by"] == "student"
    assert rows[withdrawn_id]["decided_at"] is not None
    assert rows[plain_id]["status"] == "pending"
    assert rows[plain_id]["decision"] is None
    assert constraint is not None
    assert "withdrawn" not in constraint

    restore = _alembic(postgres_url, "upgrade", "head")
    assert restore.returncode == 0, restore.stderr


async def test_friend_api_key_migration_preserves_existing_rows_and_enforces_constraints(
    postgres_url: str,
) -> None:
    down = _alembic(postgres_url, "downgrade", "0020_review_item_withdrawn")
    assert down.returncode == 0, down.stderr

    owner_hash = "a" * 64
    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO mcp_tokens (scope, token_hash) VALUES ('ada', :token_hash)"),
                {"token_hash": owner_hash},
            )
    finally:
        await engine.dispose()

    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    key_id = uuid.uuid4()
    friend_hash = "b" * 64
    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            owner_rows = (
                (await connection.execute(text("SELECT scope, token_hash FROM mcp_tokens")))
                .mappings()
                .all()
            )
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            indexes = set(
                (
                    await connection.execute(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = 'public' AND tablename = 'friend_api_keys'"
                        )
                    )
                ).scalars()
            )
            constraints = set(
                (
                    await connection.execute(
                        text(
                            "SELECT conname FROM pg_constraint "
                            "WHERE conrelid = 'public.friend_api_keys'::regclass"
                        )
                    )
                ).scalars()
            )
        assert revision == "0025_internal_mcp_token"
        assert [(row["scope"], row["token_hash"]) for row in owner_rows] == [("ada", owner_hash)]
        assert {
            "friend_api_keys_pkey",
            "ix_friend_api_keys_token_hash",
            "ix_friend_api_keys_created_at",
            "ix_friend_api_keys_revoked_at",
        } <= indexes
        assert {
            "ck_friend_api_keys_label",
            "ck_friend_api_keys_course_scopes",
        } <= constraints

        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO friend_api_keys "
                    "(id, label, course_scopes, token_hash) VALUES "
                    "(:id, 'Valid key', CAST(:scopes AS jsonb), :token_hash)"
                ),
                {
                    "id": key_id,
                    "scopes": json.dumps(["ada", "euler"]),
                    "token_hash": friend_hash,
                },
            )

        invalid_rows = [
            (["ada"], "c" * 64, "   "),
            ([], "d" * 64, "Empty scopes"),
            (["biology"], "e" * 64, "Unknown course"),
            (["atlas"], "f" * 64, "Owner scope"),
        ]
        for scopes, token_hash, label in invalid_rows:
            with pytest.raises(IntegrityError):
                async with engine.begin() as connection:
                    await connection.execute(
                        text(
                            "INSERT INTO friend_api_keys "
                            "(id, label, course_scopes, token_hash) VALUES "
                            "(:id, :label, CAST(:scopes AS jsonb), :token_hash)"
                        ),
                        {
                            "id": uuid.uuid4(),
                            "label": label,
                            "scopes": json.dumps(scopes),
                            "token_hash": token_hash,
                        },
                    )

        with pytest.raises(IntegrityError):
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO friend_api_keys "
                        "(id, label, course_scopes, token_hash) VALUES "
                        "(:id, 'Duplicate hash', CAST(:scopes AS jsonb), :token_hash)"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "scopes": json.dumps(["ada"]),
                        "token_hash": friend_hash,
                    },
                )
    finally:
        await engine.dispose()

    rollback = _alembic(postgres_url, "downgrade", "0020_review_item_withdrawn")
    assert rollback.returncode == 0, rollback.stderr
    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            table = await connection.scalar(text("SELECT to_regclass('public.friend_api_keys')"))
            owner_rows = (
                (await connection.execute(text("SELECT scope, token_hash FROM mcp_tokens")))
                .mappings()
                .all()
            )
        assert table is None
        assert [(row["scope"], row["token_hash"]) for row in owner_rows] == [("ada", owner_hash)]
    finally:
        await engine.dispose()

    restore = _alembic(postgres_url, "upgrade", "head")
    assert restore.returncode == 0, restore.stderr


async def test_internal_mcp_token_migration_adds_owner_scope_and_revocation(
    postgres_url: str,
) -> None:
    down = _alembic(postgres_url, "downgrade", "0024_oauth_registration")
    assert down.returncode == 0, down.stderr

    ada_hash = "1" * 64
    euler_hash = "2" * 64
    owner_hash = "3" * 64
    engine = create_async_engine(postgres_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO mcp_tokens (scope, token_hash) VALUES "
                    "('ada', :ada_hash), ('euler', :euler_hash)"
                ),
                {"ada_hash": ada_hash, "euler_hash": euler_hash},
            )
    finally:
        await engine.dispose()

    up = _alembic(postgres_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            columns = set(
                (
                    await connection.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'mcp_tokens'"
                        )
                    )
                ).scalars()
            )
        assert "revoked_at" in columns

        async with engine.begin() as connection:
            await connection.execute(
                text("INSERT INTO mcp_tokens (scope, token_hash) VALUES ('owner', :owner_hash)"),
                {"owner_hash": owner_hash},
            )
            await connection.execute(
                text("UPDATE mcp_tokens SET revoked_at = now() WHERE scope = 'euler'")
            )

        with pytest.raises(IntegrityError):
            async with engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO mcp_tokens (scope, token_hash) VALUES ('unknown', :token_hash)"
                    ),
                    {"token_hash": "4" * 64},
                )
    finally:
        await engine.dispose()

    rollback = _alembic(postgres_url, "downgrade", "0024_oauth_registration")
    assert rollback.returncode == 0, rollback.stderr

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            columns = set(
                (
                    await connection.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_name = 'mcp_tokens'"
                        )
                    )
                ).scalars()
            )
            rows = (
                (await connection.execute(text("SELECT scope, token_hash FROM mcp_tokens")))
                .mappings()
                .all()
            )
        assert "revoked_at" not in columns
        # Active legacy rows survive; the owner row and revoked legacy row do
        # not resurrect as active tokens under the older schema.
        assert [(row["scope"], row["token_hash"]) for row in rows] == [("ada", ada_hash)]
    finally:
        await engine.dispose()

    restore = _alembic(postgres_url, "upgrade", "head")
    assert restore.returncode == 0, restore.stderr
