from __future__ import annotations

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

    assert revision == "0005_chunks_search"
    assert vector == "vector"
    assert {
        "users",
        "auth_sessions",
        "login_attempts",
        "jobs",
        "worker_heartbeats",
        "doctor_runs",
        "system_config",
        "sources",
        "source_pages",
        "chunks",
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
    assert revision == "0005_chunks_search"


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
