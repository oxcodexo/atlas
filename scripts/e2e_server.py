#!/usr/bin/env python3
"""Start a disposable full stack for the Playwright login smoke test.

PostgreSQL runs in a testcontainer, migrations use the production Alembic
chain, the real worker process records a heartbeat, and uvicorn serves the
built React app. Everything is torn down when Playwright stops this process.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import uvicorn
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "frontend" / "dist"
E2E_PASSWORD = os.environ.get("ATLAS_E2E_PASSWORD", "atlas-e2e-password")

# A pre-registered client with a fixed id, for the OAuth connection tests.
SEED_OAUTH_CLIENT = """
import asyncio
from atlas.config import get_settings
from atlas.db import Database
from atlas.oauth import create_client

async def seed():
    database = Database(get_settings().database_dsn)
    async with database.session() as session:
        row, _ = await create_client(
            session,
            name="E2E client",
            redirect_uris=["http://127.0.0.1:8010/e2e-callback"],
            actor="e2e",
        )
        row.client_id = "atlas_client_e2e"
        await session.commit()
    await database.dispose()

asyncio.run(seed())
"""


def main() -> int:
    if not (STATIC_DIR / "index.html").is_file():
        print(
            "frontend/dist is missing; run `npm --prefix frontend run build` first.",
            file=sys.stderr,
        )
        return 1

    with (
        PostgresContainer(
            "pgvector/pgvector:pg17",
            driver="asyncpg",
            username="atlas",
            password="atlas",
            dbname="atlas",
        ) as postgres,
        tempfile.TemporaryDirectory(prefix="atlas-e2e-wiki-") as wiki_dir,
    ):
        os.environ.update(
            {
                "ATLAS_ENVIRONMENT": "e2e",
                "ATLAS_DATABASE_URL": postgres.get_connection_url(),
                "ATLAS_SECRET_KEY": "e2e-secret-key-that-is-long-enough-for-validation",
                "ATLAS_ADMIN_USERNAME": "student",
                "ATLAS_ADMIN_PASSWORD": E2E_PASSWORD,
                "ATLAS_STATIC_DIR": str(STATIC_DIR),
                "ATLAS_WIKI_DIR": wiki_dir,
                "ATLAS_GATEWAY_URL": "http://127.0.0.1:9",
                "ATLAS_ROUTER_URL": "http://127.0.0.1:9/v1",
                "ATLAS_GATEWAY_TOKEN": "e2e-gateway-token",
                "ATLAS_ROUTER_API_KEY": "e2e-router-key",
                "ATLAS_HEALTH_TIMEOUT_SECONDS": "0.5",
                "ATLAS_LOG_LEVEL": "WARNING",
                "ATLAS_COOKIE_SECURE": "false",
                "ATLAS_MCP_ORIGIN": "http://127.0.0.1:8010",
                "ATLAS_AUTH_ORIGIN": "http://127.0.0.1:8010",
            }
        )

        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT,
            check=True,
        )
        subprocess.run(
            [sys.executable, "-c", SEED_OAUTH_CLIENT],
            cwd=ROOT,
            check=True,
        )
        worker = subprocess.Popen(
            [sys.executable, "-m", "atlas.worker"],
            cwd=ROOT,
            env=os.environ.copy(),
        )
        try:
            config = uvicorn.Config(
                "atlas.asgi:app",
                host="127.0.0.1",
                port=8010,
                log_level="warning",
            )
            server = uvicorn.Server(config)

            def request_shutdown(signum: int, frame: object) -> None:
                server.should_exit = True

            signal.signal(signal.SIGTERM, request_shutdown)
            signal.signal(signal.SIGINT, request_shutdown)
            server.run()
        finally:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
