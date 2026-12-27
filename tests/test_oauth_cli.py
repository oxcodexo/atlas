"""CLI registration of pre-registered OAuth clients."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from atlas.config import Settings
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
