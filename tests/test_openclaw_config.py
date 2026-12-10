"""Contract tests for the versioned OpenClaw gateway and ADA tutor setup.

The gateway config is an integration boundary: a typo in the provider URL, MCP
URL, token reference, or tool allowlist is only discovered when a live tutor run
fails. These tests pin the operator-facing contract without starting the stack.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "docker" / "openclaw.json"
WORKSPACE_DIR = ROOT / "docker" / "openclaw" / "workspace-ada"
COMPOSE_PATH = ROOT / "compose.yaml"
ENV_EXAMPLE_PATH = ROOT / ".env.example"

READ_TOOLS = {
    "wiki_index",
    "wiki_search",
    "wiki_get",
    "source_search",
    "source_get_page",
    "wiki_lint",
    "user_profile",
}
WRITE_TOOLS = {
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "review_status",
}
EXPECTED_ENV = {
    "ATLAS_ROUTER_API_KEY": "router-key",
    "ATLAS_ADA_MCP_TOKEN": "ada-mcp-token",
    "OPENCLAW_ADA_MODEL": "atlas-reasoning",
}
FORBIDDEN_TOOL_GROUPS = {
    "group:runtime",
    "group:fs",
    "group:ui",
    "group:sessions",
    "group:nodes",
    "group:automation",
    "group:messaging",
    "group:media",
    "group:agents",
    "group:memory",
}


def config_text() -> str:
    return CONFIG_PATH.read_text(encoding="utf-8")


def config() -> dict[str, Any]:
    raw = config_text()
    for key, value in EXPECTED_ENV.items():
        raw = raw.replace(f"${{{key}}}", value)
    return cast(dict[str, Any], json.loads(raw))


def test_openclaw_config_is_json_and_only_references_known_env() -> None:
    raw = config_text()
    assert json.loads(raw)
    references = set(re.findall(r"\$\{([A-Z0-9_]+)\}", raw))

    assert references
    assert references <= set(EXPECTED_ENV)


def test_provider_points_at_ninerouter_with_an_openai_compatible_api() -> None:
    provider = config()["models"]["providers"]["ninerouter"]

    assert provider["baseUrl"] == "http://router:20128/v1"
    assert provider["api"] == "openai-completions"
    assert provider["apiKey"] == EXPECTED_ENV["ATLAS_ROUTER_API_KEY"]
    assert [model["id"] for model in provider["models"]] == [EXPECTED_ENV["OPENCLAW_ADA_MODEL"]]
    model = provider["models"][0]
    assert model["input"] == ["text"]
    # The model id is operator-selectable, so the default budget must fit a
    # small tool-capable 9Router model rather than assume a 200k context.
    assert 8_000 <= model["contextWindow"] <= 64_000
    assert 1_024 <= model["maxTokens"] <= 8_192


def test_ada_has_an_isolated_workspace_model_session_and_tool_policy() -> None:
    ada = config()["agents"]["entries"]["ada"]

    assert ada["name"] == "ADA"
    assert ada["workspace"] == "/home/node/.openclaw/workspace-ada"
    # The agent directory owns the auth store and the per-agent session SQLite
    # database, so ADA never shares a session store with another agent.
    assert ada["agentDir"] == "/home/node/.openclaw/agents/ada/agent"
    assert ada["model"] == f"ninerouter/{EXPECTED_ENV['OPENCLAW_ADA_MODEL']}"
    assert ada["sandbox"]["mode"] == "off"

    tools = ada["tools"]
    assert tools["profile"] == "minimal"
    assert "allow" not in tools
    assert {"bundle-mcp", "web_search", "web_fetch"} <= set(tools["alsoAllow"])
    assert set(tools["deny"]) >= FORBIDDEN_TOOL_GROUPS


def test_mcp_server_uses_the_ada_scope_and_read_write_tool_filter() -> None:
    server = config()["mcp"]["servers"]["atlas-ada"]

    assert server["url"] == "http://study:8000/mcp/ada"
    assert server["transport"] == "streamable-http"
    assert server["enabled"] is True
    assert server["headers"]["Authorization"] == f"Bearer {EXPECTED_ENV['ATLAS_ADA_MCP_TOKEN']}"
    assert "Bearer ${ATLAS_ADA_MCP_TOKEN}" in config_text()
    assert set(server["toolFilter"]["include"]) == READ_TOOLS | WRITE_TOOLS


def test_audit_records_agent_tool_and_message_activity() -> None:
    audit = config()["logging"]["audit"]

    assert audit["enabled"] is True
    assert audit["executionIdentity"] is True
    assert audit["messages"] in {"direct", "all"}


def test_workspace_bootstrap_files_exist_and_state_the_tutor_contract() -> None:
    agents_md = (WORKSPACE_DIR / "AGENTS.md").read_text(encoding="utf-8")
    soul_md = (WORKSPACE_DIR / "SOUL.md").read_text(encoding="utf-8")
    identity_md = (WORKSPACE_DIR / "IDENTITY.md").read_text(encoding="utf-8")

    assert "ADA" in agents_md
    assert "ADA" in identity_md
    assert "tutor" in soul_md.casefold()

    prompt = "\n".join((agents_md, soul_md, identity_md)).casefold()
    required_words = {
        "user_profile",
        "citation_url",
        "external",
        "restricted",
        "personal",
        "shell",
        "preserve",
    }
    assert required_words <= set(re.findall(r"[a-z_]+", prompt))
    # Exact phrases make the language fallback, gap statement, and citation link
    # contract reviewable, not just implied by longer prose.
    assert "latest user message" in prompt
    assert "citation_url" in prompt
    assert "evidence gap" in prompt
    assert "**external**" in prompt
    assert "**externe**" in prompt


def test_compose_passes_provider_and_mcp_secrets_to_the_gateway() -> None:
    compose = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    gateway = compose["services"]["gateway"]
    environment = gateway["environment"]

    assert environment["ATLAS_ROUTER_API_KEY"] == "${ATLAS_ROUTER_API_KEY:-}"
    assert environment["ATLAS_ADA_MCP_TOKEN"] == "${ATLAS_ADA_MCP_TOKEN:-}"
    assert environment["OPENCLAW_ADA_MODEL"] == "${OPENCLAW_ADA_MODEL:-atlas-reasoning}"
    assert (
        "./docker/openclaw/workspace-ada:/home/node/.openclaw/workspace-ada:ro"
        in gateway["volumes"]
    )


def test_env_example_documents_the_agent_secrets() -> None:
    env_example = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")

    assert "ATLAS_ADA_MCP_TOKEN=" in env_example
    assert "OPENCLAW_ADA_MODEL=atlas-reasoning" in env_example
