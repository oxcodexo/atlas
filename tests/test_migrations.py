from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid

from sqlalchemy import text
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

    assert revision == "0018_batch_duplicate_versions"
    assert vector == "vector"
    assert {
        "users",
        "auth_sessions",
        "login_attempts",
        "mcp_tokens",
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
    assert revision == "0018_batch_duplicate_versions"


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
