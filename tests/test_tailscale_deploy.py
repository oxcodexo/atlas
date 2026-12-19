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
    # Dashboard widgets load from OpenClaw's dedicated sandbox listener on
    # Gateway port + 1. Without the loopback publication every pinned widget
    # card fails authorization after its refresh attempts.
    assert "127.0.0.1:18790:18790" in published
    assert "127.0.0.1:20128:20128" in published


def test_study_trusts_forwarded_headers_only_from_private_proxies() -> None:
    study = compose()["services"]["study"]
    environment = study["environment"]

    assert environment["FORWARDED_ALLOW_IPS"] == (
        "${FORWARDED_ALLOW_IPS:-127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7}"
    )
    assert environment["ATLAS_COOKIE_SECURE"] == "${ATLAS_COOKIE_SECURE:-auto}"

    dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")
    assert "--proxy-headers" in dockerfile
    assert "--forwarded-allow-ips" not in dockerfile

    dev_command = yaml.safe_load(COMPOSE_DEV_PATH.read_text(encoding="utf-8"))["services"]["study"][
        "command"
    ]
    assert "--proxy-headers" in dev_command
    assert "--forwarded-allow-ips" not in dev_command


def test_tailscale_script_is_shell_valid_and_serve_only() -> None:
    subprocess.run(["bash", "-n", str(SCRIPT_PATH)], check=True)
    script = SCRIPT_PATH.read_text(encoding="utf-8")

    assert SCRIPT_PATH.stat().st_mode & stat.S_IXUSR
    assert "STUDY_HTTPS_PORT=443" in script
    assert "CONTROL_UI_HTTPS_PORT=8443" in script
    assert "SANDBOX_HTTPS_PORT=9443" in script
    assert '"$STUDY_TARGET"' in script
    assert '"$CONTROL_UI_TARGET"' in script
    assert '"$SANDBOX_TARGET"' in script
    assert "http://127.0.0.1:18790" in script
    assert "gateway:18790" in script
    assert "tailscale serve --bg" in script
    assert "tailscale funnel --bg" not in script
    assert "tailscale funnel status" in script
    assert 'grep -q "(Funnel on)"' in script
    assert "0.0.0.0" not in script

    for key in (
        "ATLAS_PUBLIC_BASE_URL",
        "ATLAS_COOKIE_SECURE",
        "ATLAS_TAILSCALE_CONTROL_UI_ORIGIN",
        "ATLAS_TAILSCALE_SANDBOX_ORIGIN",
    ):
        assert key in script
    assert "docker compose" in script
    assert "up -d --force-recreate --no-build gateway study" in script
    assert "com.docker.compose.project.config_files" in script
    assert "router:20128" in script
    assert "an ATLAS Serve route is still configured" in script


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
        "docker compose port gateway 18790",
        "docker compose port router 20128",
    ):
        assert command in docs

    for phrase in (
        "Secure",
        "source viewer",
        "wiki",
        "quiz",
        "Control UI chat",
        "widget sandbox",
        "http://127.0.0.1:8000",
        "no public port",
    ):
        assert phrase in docs
