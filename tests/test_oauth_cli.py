"""CLI registration of pre-registered OAuth clients."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys

from atlas.config import Settings
from atlas.db import Database
from atlas.friend_keys import create_friend_key
from atlas.oauth import create_client, exchange_code, issue_code
from tests.conftest import REPO_ROOT, TEST_SECRET


def run_cli(settings: Settings, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "ATLAS_DATABASE_URL": settings.database_url,
        "ATLAS_SECRET_KEY": TEST_SECRET,
        "ATLAS_ENVIRONMENT": "test",
    }
    return subprocess.run(
        [sys.executable, "-m", "atlas.cli", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_oauth_client_create_prints_the_secret_once(settings: Settings) -> None:
    created = run_cli(
        settings,
        "oauth-client-create",
        "--name",
        "CLI client",
        "--redirect-uri",
        "https://client.example/cb",
        "--confidential",
        "--json",
    )
    assert created.returncode == 0, created.stderr
    body = json.loads(created.stdout)
    assert body["client_id"].startswith("atlas_client_")
    assert body["client_secret"].startswith("atlas_cs_")
    assert body["redirect_uris"] == ["https://client.example/cb"]


def test_oauth_client_create_rejects_an_insecure_redirect(settings: Settings) -> None:
    result = run_cli(
        settings, "oauth-client-create", "--name", "Bad", "--redirect-uri", "http://evil.example/cb"
    )
    assert result.returncode == 1
    assert "https" in result.stderr


def test_connection_commands_report_missing_things(settings: Settings) -> None:
    created = run_cli(settings, "friend-key-create", "--label", "Cara", "--course", "ada", "--json")
    key_id = json.loads(created.stdout)["id"]
    listed = run_cli(settings, "friend-key-connection-list", key_id, "--json")
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == {"items": []}
    missing = run_cli(settings, "friend-key-connection-revoke", key_id, key_id)
    assert missing.returncode == 1
    assert "oauth_connection.not_found" in missing.stderr


async def test_connection_commands_list_and_revoke(settings: Settings, database: Database) -> None:
    async with database.session() as session:
        key, _ = await create_friend_key(
            session, label="Dana", course_scopes=["ada"], actor="student"
        )
        client, _ = await create_client(
            session, name="Phone", redirect_uris=["https://client.example/cb"], actor="student"
        )
        verifier = "v" * 64
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        code = await issue_code(
            session,
            client=client,
            key=key,
            courses=["ada"],
            redirect_uri="https://client.example/cb",
            resource="https://mcp.example/mcp",
            code_challenge=challenge.decode().rstrip("="),
            ttl_seconds=60,
        )
        tokens = await exchange_code(
            session,
            client=client,
            code=code,
            redirect_uri="https://client.example/cb",
            verifier=verifier,
            resource=None,
            access_ttl_seconds=60,
            refresh_ttl_seconds=60,
        )

    listed = run_cli(settings, "friend-key-connection-list", str(key.id), "--json")
    [item] = json.loads(listed.stdout)["items"]
    assert (item["client_name"], item["status"]) == ("Phone", "active")
    assert tokens.refresh_token not in listed.stdout
    revoked = run_cli(settings, "friend-key-connection-revoke", str(key.id), item["id"])
    assert revoked.returncode == 0, revoked.stderr
    assert "revoked" in revoked.stdout
