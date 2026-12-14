"""Contract tests for the optional Tailscale Serve deployment path.

The default stack must stay loopback-only. Remote access is an explicit opt-in
that only adds tailnet Serve routes, swaps the public origin, and enables
Secure cookies through trusted proxy headers.
"""

from __future__ import annotations

import stat
import subprocess
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_PATH = ROOT / "compose.yaml"
COMPOSE_DEV_PATH = ROOT / "compose.dev.yaml"
DOCKERFILE_PATH = ROOT / "Dockerfile"
SCRIPT_PATH = ROOT / "scripts" / "tailscale-serve.sh"
OPERATIONS_PATH = ROOT / "docs" / "operations.md"


def compose() -> dict[str, Any]:
    return yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))


def test_compose_publishes_only_loopback_host_ports() -> None:
    published: list[str] = []
    for name, service in compose()["services"].items():
        assert "network_mode" not in service, name
        for mapping in service.get("ports", []):
            assert isinstance(mapping, str), (name, mapping)
            assert mapping.startswith("127.0.0.1:"), (name, mapping)
            published.append(mapping)

    assert "127.0.0.1:8000:8000" in published
    assert "127.0.0.1:18789:18789" in published
    assert "127.0.0.1:20128:20128" in published


def test_study_trusts_forwarded_headers_behind_the_loopback_boundary() -> None:
    study = compose()["services"]["study"]
    environment = study["environment"]

    assert environment["FORWARDED_ALLOW_IPS"] == "*"
    assert environment["ATLAS_COOKIE_SECURE"] == "${ATLAS_COOKIE_SECURE:-auto}"

    dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")
    assert "--proxy-headers" in dockerfile
    assert '"--forwarded-allow-ips", "*"' in dockerfile

    dev_command = yaml.safe_load(COMPOSE_DEV_PATH.read_text(encoding="utf-8"))["services"]["study"][
        "command"
    ]
    assert "--proxy-headers" in dev_command
    assert dev_command[dev_command.index("--forwarded-allow-ips") + 1] == "*"


def test_tailscale_script_is_shell_valid_and_serve_only() -> None:
    subprocess.run(["bash", "-n", str(SCRIPT_PATH)], check=True)
    script = SCRIPT_PATH.read_text(encoding="utf-8")

    assert SCRIPT_PATH.stat().st_mode & stat.S_IXUSR
    assert "STUDY_HTTPS_PORT=443" in script
    assert "CONTROL_UI_HTTPS_PORT=8443" in script
    assert '"$STUDY_TARGET"' in script
    assert '"$CONTROL_UI_TARGET"' in script
    assert "tailscale serve --bg" in script
    assert "tailscale funnel --bg" not in script
    assert "tailscale funnel status" in script
    assert 'grep -q "(Funnel on)"' in script
    assert "0.0.0.0" not in script

    for key in (
        "ATLAS_PUBLIC_BASE_URL",
        "ATLAS_COOKIE_SECURE",
        "ATLAS_TAILSCALE_CONTROL_UI_ORIGIN",
    ):
        assert key in script
    assert "docker compose up -d --force-recreate gateway study" in script


def test_operations_docs_cover_enable_disable_audit_and_remote_checklist() -> None:
    docs = OPERATIONS_PATH.read_text(encoding="utf-8")

    assert "## Remote access with Tailscale" in docs
    for command in (
        "scripts/tailscale-serve.sh enable",
        "scripts/tailscale-serve.sh disable",
        "scripts/tailscale-serve.sh status",
        "tailscale serve status",
        "tailscale funnel status",
        "docker compose port study 8000",
        "docker compose port gateway 18789",
    ):
        assert command in docs

    for phrase in (
        "Secure",
        "source viewer",
        "wiki",
        "quiz",
        "Control UI chat",
        "http://127.0.0.1:8000",
        "no public port",
    ):
        assert phrase in docs
