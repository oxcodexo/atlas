"""Contract tests for the versioned OpenClaw multi-agent fleet.

The gateway config is an integration boundary: a typo in a provider URL, MCP
URL, token reference, agent id, or tool allowlist is only discovered when a live
tutor run fails. These tests pin the operator-facing contract without starting
the stack.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "docker" / "openclaw.json"
WORKSPACE_ROOT = ROOT / "docker" / "openclaw"
COMPOSE_PATH = ROOT / "compose.yaml"
ENV_EXAMPLE_PATH = ROOT / ".env.example"
SMOKE_PATH = ROOT / "scripts" / "smoke_atlas_delegation.py"
MAKEFILE_PATH = ROOT / "Makefile"
ENTRYPOINT_PATH = ROOT / "docker" / "openclaw" / "gateway-entrypoint.sh"
SCOPE_GUARD_PATH = ROOT / "docker" / "openclaw" / "plugin-scope-guard"

COURSES = {
    "ada": {
        "tutor": "ADA",
        "fr": "Programmation Python & Structures de Données",
        "en": "Python Programming & Data Structures",
        "emoji": "🐍",
        "source_title": "Python Bases et boucles",
    },
    "euler": {
        "tutor": "EULER",
        "fr": "Mathématiques Appliquées à l'IA",
        "en": "Applied Mathematics for AI",
        "emoji": "📐",
        "source_title": "Mathématiques Appliquées à l'IA — Notes de cours",
    },
    "turing": {
        "tutor": "TURING",
        "fr": "Fondements de l'IA et du Machine Learning",
        "en": "Foundations of AI and Machine Learning",
        "emoji": "🤖",
        "source_title": "Fondements de l'IA et du Machine Learning — Notes de cours",
    },
    "codd": {
        "tutor": "CODD",
        "fr": "Bases de Données SQL & NoSQL",
        "en": "SQL & NoSQL Databases",
        "emoji": "🗄️",
        "source_title": "Bases de Données SQL & NoSQL — Notes de cours",
    },
    "shannon": {
        "tutor": "SHANNON",
        "fr": "Compétence Numérique & Culture IA",
        "en": "Digital Literacy & AI Culture",
        "emoji": "📡",
        "source_title": "Compétence Numérique & Culture IA — Notes de cours",
    },
    "berners": {
        "tutor": "BERNERS",
        "fr": "Développement Web & API REST Hybride",
        "en": "Web Development & Hybrid REST APIs",
        "emoji": "🌐",
        "source_title": "Développement Web & API REST Hybride — Notes de cours",
    },
}
AGENT_IDS = ("atlas", *COURSES)
TUTOR_IDS = tuple(COURSES)

READ_TOOLS = {
    "wiki_index",
    "wiki_search",
    "wiki_get",
    "source_search",
    "source_get_page",
    "wiki_lint",
    "user_profile",
    "quiz_get",
    "quiz_attempts",
    "quiz_progress_get",
    "progress_get",
    "mastery_get",
}
TUTOR_WRITE_TOOLS = {
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "review_status",
    "quiz_generate",
    "quiz_grade",
    "sandbox_run",
}
ATLAS_WRITE_TOOLS = {
    "wiki_apply",
    "review_submit",
    "review_status",
    "review_decide",
    "quiz_progress_save",
}
MCP_WRITE_TOOLS = {
    "wiki_apply",
    "wiki_propose",
    "review_submit",
    "review_decide",
    "quiz_generate",
    "quiz_grade",
    "quiz_progress_save",
    "sandbox_run",
}
ATLAS_ONLY_WRITE_TOOLS = {"review_decide", "quiz_progress_save"}
ASSESSMENT_READ_TOOLS = {
    "quiz_get",
    "quiz_attempts",
    "quiz_progress_get",
    "progress_get",
    "mastery_get",
    "review_status",
}
CROSS_COURSE_READ_TOOLS = READ_TOOLS - ASSESSMENT_READ_TOOLS
FORBIDDEN_TOOL_GROUPS = {
    "group:runtime",
    "group:fs",
    "group:ui",
    "group:nodes",
    "group:automation",
    "group:messaging",
    "group:media",
    "group:memory",
}
# `group:ui` bundles show_widget with the other UI surfaces. ATLAS keeps only
# show_widget, ask_user, and progress_card for the chat-first study loop; every
# other UI tool is denied explicitly after group:ui is removed from its deny
# list. Tutors keep the whole group and both study-loop tools denied.
ATLAS_ALLOWED_UI_TOOLS = {"ask_user", "progress_card", "show_widget"}
# OpenClaw 2026.9.4 expands the bare `canvas` policy name to `show_widget`
# before filtering the tool surface, so the pattern must be a glob: `canvas*`
# denies the real canvas tool without re-denying the widget tool.
ATLAS_DENIED_UI_TOOLS = {"browser", "screen", "dashboard", "terminal", "portal", "canvas*"}
# Pinned OpenClaw 2026.9.4 policy rewrites from
# `dist/tool-policy-DsKZFMcK.mjs`. `update_plan` is a compatibility alias for
# `progress_card`, and the `canvas` policy family promotes `show_widget`.
# Mirroring these mappings lets the tests assert the effective UI policy rather
# than only the raw config list.
SHIPPED_CORE_POLICY_RENAMES = {"update_plan": "progress_card"}
SHIPPED_PLUGIN_POLICY_FAMILY_CORE_TOOLS = {"canvas": ("show_widget",)}
UI_GROUP_TOOLS = {"browser", "screen", "dashboard", "terminal", "portal", "canvas", "show_widget"}


def effective_deny_patterns(deny: list[str]) -> list[str]:
    """Approximate the pinned OpenClaw deny-list expansion for UI checks."""

    patterns: list[str] = []
    for entry in deny:
        name = entry.strip().lower()
        name = SHIPPED_CORE_POLICY_RENAMES.get(name, name)
        if name == "group:ui":
            patterns.extend(UI_GROUP_TOOLS)
        elif name.startswith("group:"):
            # Other groups do not contain the UI tools under test.
            continue
        else:
            patterns.extend(SHIPPED_PLUGIN_POLICY_FAMILY_CORE_TOOLS.get(name, (name,)))
    return patterns


def denies(deny: list[str], tool: str) -> bool:
    return any(fnmatch.fnmatchcase(tool, pattern) for pattern in effective_deny_patterns(deny))


# The group denies cover shell, filesystem, browser, node, messaging, media,
# and memory tools. These names are denied explicitly because they are either
# outside those groups (web, gateway config) or finer-grained host surfaces.
# `openclaw` is the gateway/config tool itself: it must never be callable by an
# agent, even when the runtime group is denied.
FORBIDDEN_TOOL_NAMES = {
    "openclaw",
    "web_search",
    "web_fetch",
    "dir_fetch",
    "dir_list",
    "file_fetch",
    "file_write",
    "file_delete",
    "file_move",
    "node_inference",
    "nodes",
    "x_search",
    "skill_workshop",
}
EXPECTED_ENV = {
    "ATLAS_ROUTER_API_KEY": "router-key",
    "ATLAS_CONTROL_UI_ORIGIN": "https://ctrl.atlas-test.example",
    "ATLAS_SANDBOX_ORIGIN": "https://sandbox.atlas-test.example",
    "ATLAS_MCP_TOKEN": "owner-mcp-token",
    "OPENCLAW_TRUSTED_PROXIES": "172.30.0.0/24",
    **{f"OPENCLAW_{agent_id.upper()}_MODEL": f"{agent_id}-model" for agent_id in AGENT_IDS},
}
DEFAULT_MODEL_ENV = {
    f"OPENCLAW_{agent_id.upper()}_MODEL": "atlas-reasoning" for agent_id in AGENT_IDS
}


def config_text() -> str:
    return CONFIG_PATH.read_text(encoding="utf-8")


def config() -> dict[str, Any]:
    raw = config_text()
    for key, value in EXPECTED_ENV.items():
        raw = raw.replace(f"${{{key}}}", value)
    return cast(dict[str, Any], json.loads(raw))


def workspace(agent_id: str) -> Path:
    return WORKSPACE_ROOT / f"workspace-{agent_id}"


def prompt_text(agent_id: str) -> str:
    directory = workspace(agent_id)
    files = ("AGENTS.md", "SOUL.md", "IDENTITY.md")
    return "\n".join((directory / name).read_text(encoding="utf-8") for name in files)


def test_openclaw_config_is_json_and_only_references_known_env() -> None:
    raw = config_text()
    assert json.loads(raw)
    references = set(re.findall(r"\$\{([A-Z0-9_]+)\}", raw))

    assert references
    assert references <= set(EXPECTED_ENV)


def test_control_ui_allows_loopback_and_configured_public_origins() -> None:
    origins = config()["gateway"]["controlUi"]["allowedOrigins"]

    # Loopback stays in the list even when a public deployment points the env
    # var at the Control UI origin, so the host-local UI keeps working.
    assert "http://127.0.0.1:18789" in origins
    assert "http://localhost:18789" in origins
    assert EXPECTED_ENV["ATLAS_CONTROL_UI_ORIGIN"] in origins
    assert all(origin.startswith(("http://", "https://")) for origin in origins)
    assert not any(":8443" in origin or ":9443" in origin for origin in origins)


def test_gateway_trusts_only_configured_proxy_sources_and_keeps_token_auth() -> None:
    gateway = config()["gateway"]

    assert gateway["trustedProxies"] == [EXPECTED_ENV["OPENCLAW_TRUSTED_PROXIES"]]
    # trustedProxies is for client attribution only: keep token auth and do not
    # enable trusted-proxy authentication or X-Real-IP fallback.
    assert gateway["auth"] == {"mode": "token"}
    assert "allowRealIpFallback" not in gateway


def test_widget_sandbox_uses_a_dedicated_origin_routed_to_the_sandbox_listener() -> None:
    apps = config()["mcp"]["apps"]

    # Dashboard widgets load in a dedicated double-iframe origin, so the
    # sandbox origin must not collide with the Control UI or the Gateway.
    assert apps["sandboxOrigin"] == EXPECTED_ENV["ATLAS_SANDBOX_ORIGIN"]
    assert apps.get("enabled", False) is False
    assert apps["sandboxOrigin"] != EXPECTED_ENV["ATLAS_CONTROL_UI_ORIGIN"]
    assert apps["sandboxOrigin"].startswith("https://")
    assert not apps["sandboxOrigin"].endswith((":8443", ":9443"))


def test_provider_declares_one_budgeted_model_connection_per_agent() -> None:
    provider = config()["models"]["providers"]["ninerouter"]

    assert provider["baseUrl"] == "http://router:20128/v1"
    assert provider["api"] == "openai-completions"
    assert provider["apiKey"] == EXPECTED_ENV["ATLAS_ROUTER_API_KEY"]
    assert [model["id"] for model in provider["models"]] == [
        EXPECTED_ENV[f"OPENCLAW_{agent_id.upper()}_MODEL"] for agent_id in AGENT_IDS
    ]
    for model in provider["models"]:
        assert model["input"] == ["text"]
        # The model id is operator-selectable. The default budget matches the
        # default `atlas-reasoning` route (200k context / 32k output) and stays
        # within Gemini 3.5 Flash Lite's published 1M / 65k limits. Lower it
        # when selecting a smaller model.
        assert model["contextWindow"] == 200_000
        assert model["maxTokens"] == 32_000


def test_agents_form_an_explicit_seven_agent_roster() -> None:
    agents = config()["agents"]

    assert agents["ownership"] == "explicit"
    assert tuple(agents["entries"]) == AGENT_IDS
    # With an explicit roster, a legacy default marker is not allowed: the
    # caller must name the agent, and the smoke test names ATLAS.
    assert all("default" not in entry for entry in agents["entries"].values())


@pytest.mark.parametrize("agent_id", TUTOR_IDS)
def test_each_tutor_has_its_own_workspace_model_session_and_course_pairing(
    agent_id: str,
) -> None:
    course = COURSES[agent_id]
    entry = config()["agents"]["entries"][agent_id]

    assert entry["name"] == course["tutor"]
    assert entry["workspace"] == f"/home/node/.openclaw/workspace-{agent_id}"
    # The agent directory owns the auth store and the per-agent session SQLite
    # database, so a tutor never shares a session store with another agent.
    assert entry["agentDir"] == f"/home/node/.openclaw/agents/{agent_id}/agent"
    assert entry["model"] == f"ninerouter/{EXPECTED_ENV[f'OPENCLAW_{agent_id.upper()}_MODEL']}"
    assert entry["sandbox"]["mode"] == "off"
    assert entry["skills"] == []
    assert entry["identity"]["name"] == course["tutor"]
    assert entry["identity"]["emoji"] == course["emoji"]

    # The confirmed course pairing is visible in the versioned agent config.
    description = json.dumps(entry, ensure_ascii=False).casefold()
    assert agent_id in description
    assert course["fr"].casefold() in description
    assert course["en"].casefold() in description


@pytest.mark.parametrize("agent_id", TUTOR_IDS)
def test_each_tutor_denies_host_tools_without_denying_mcp_prefixes(agent_id: str) -> None:
    entry = config()["agents"]["entries"][agent_id]
    tools = entry["tools"]

    # A restrictive allowlist would be inherited by a spawned tutor and would
    # remove that tutor's own MCP prefix from the child session. Isolation is
    # therefore deny-based: full profile, then deny every host-facing tool
    # group. Cross-scope MCP writes are blocked by the scope-guard hook, not by
    # a prefix deny, because the deny would be inherited by the child session.
    assert tools["profile"] == "full"
    assert "allow" not in tools
    assert "alsoAllow" not in tools
    deny = set(tools["deny"])
    assert not {item for item in deny if item.startswith("atlas-")}

    assert deny >= FORBIDDEN_TOOL_GROUPS | {"group:sessions", "group:agents"}
    assert deny >= FORBIDDEN_TOOL_NAMES
    # A tutor never has the main-session UI tools: group:ui (covered by
    # FORBIDDEN_TOOL_GROUPS above) removes show_widget, and the explicit denies
    # remove the two tools that live in group:agents.
    assert {"ask_user", "progress_card"} <= deny
    # `bundle-mcp` must stay available: it is the runtime tool that materializes
    # the scoped MCP servers. Denying it would remove every MCP tool.
    assert "bundle-mcp" not in deny


def test_atlas_delegates_with_session_tools_but_has_no_shell_config_or_host_tools() -> None:
    entry = config()["agents"]["entries"]["atlas"]
    tools = entry["tools"]

    assert entry["name"] == "ATLAS"
    assert entry["workspace"] == "/home/node/.openclaw/workspace-atlas"
    assert entry["agentDir"] == "/home/node/.openclaw/agents/atlas/agent"
    assert entry["model"] == f"ninerouter/{EXPECTED_ENV['OPENCLAW_ATLAS_MODEL']}"
    assert entry["sandbox"]["mode"] == "off"
    assert entry["skills"] == []
    assert tools["profile"] == "full"
    assert "allow" not in tools
    assert "alsoAllow" not in tools

    deny = set(tools["deny"])
    # ATLAS may read every course, but it must not write outside its own
    # synthesis scope. A per-prefix deny would be inherited by a spawned tutor
    # and would remove that tutor's own MCP tools, so the scope-guard hook
    # enforces the write boundary at call time instead.
    assert not {item for item in deny if item.startswith("atlas-")}
    assert deny >= FORBIDDEN_TOOL_GROUPS - {"group:ui"}
    assert deny >= ATLAS_DENIED_UI_TOOLS
    assert deny.isdisjoint(ATLAS_ALLOWED_UI_TOOLS)
    # `update_plan` is the compatibility alias for progress_card; leaving it
    # denied would keep progress_card unavailable for ATLAS.
    assert "update_plan" not in deny
    assert "group:ui" not in deny
    assert deny >= FORBIDDEN_TOOL_NAMES
    # ATLAS needs the delegation tools, so the session group cannot be denied
    # wholesale; the individual non-delegation session tools stay denied.
    assert deny >= {
        "sessions",
        "sessions_list",
        "sessions_history",
        "sessions_search",
        "sessions_send",
        "conversations_list",
        "conversations_send",
        "conversations_turn",
        "github_identity_status",
        "github_publish",
        "agents_wait",
        "suggest_task",
        "dismiss_task",
    }
    # Delegation remains available; `bundle-mcp` is what materializes the
    # ATLAS-scoped MCP tools. Web tools are denied because no search provider
    # is configured and a failed web call must not replace course evidence.
    assert {"sessions_spawn", "sessions_yield", "subagents", "agents_list"} & deny == set()
    assert {"web_search", "web_fetch"} <= deny
    assert "group:sessions" not in deny
    assert "bundle-mcp" not in deny

    subagents = entry["subagents"]
    assert subagents["allowAgents"] == list(TUTOR_IDS)
    assert subagents["requireAgentId"] is True
    assert subagents["delegationMode"] == "prefer"


def test_effective_atlas_policy_keeps_widgets_and_denies_canvas_surfaces() -> None:
    deny = config()["agents"]["entries"]["atlas"]["tools"]["deny"]

    # The bare `canvas` name expands to show_widget in the pinned gateway, so
    # the config must use a glob for the real canvas tool.
    assert "canvas" not in deny
    assert "canvas*" in deny
    assert denies(deny, "canvas")
    assert not denies(deny, "show_widget")
    for tool in ("browser", "screen", "dashboard", "terminal", "portal"):
        assert denies(deny, tool)
    assert not denies(deny, "ask_user")
    # `update_plan` renames to progress_card before filtering, so a raw deny
    # would indirectly remove progress_card.
    assert "update_plan" not in deny
    assert not denies(deny, "progress_card")


@pytest.mark.parametrize("agent_id", TUTOR_IDS)
def test_effective_tutor_policy_denies_widgets_and_structured_questions(
    agent_id: str,
) -> None:
    deny = config()["agents"]["entries"][agent_id]["tools"]["deny"]

    for tool in ("show_widget", "canvas", "ask_user", "progress_card"):
        assert denies(deny, tool)


def test_entrypoint_generates_one_token_scoped_bundle_per_agent() -> None:
    script = ENTRYPOINT_PATH.read_text(encoding="utf-8")

    assert "for scope in atlas ada euler turing codd shannon berners" in script
    assert "ATLAS_MCP_TOKEN" in script
    assert "ATLAS_${upper}_MCP_TOKEN" in script
    assert "http://study:8000/mcp/$scope" in script
    assert '"atlas-$scope"' in script
    assert "requestTimeoutMs" in script
    # The gateway's default MCP tools/list deadline is 1.5s. The study
    # retrieval stack can exceed it on a cold start, which silently drops that
    # scope's tools from the agent.
    assert 'requestTimeoutMs": 15000' in script
    assert '"wiki_propose"' in script
    # Tokens are written into the state volume with owner-only permissions.
    assert 'chmod 600 "$plugin_dir/.mcp.json"' in script

    for tool in READ_TOOLS | TUTOR_WRITE_TOOLS | ATLAS_WRITE_TOOLS:
        assert f'"{tool}"' in script

    tutor_line = next(line for line in script.splitlines() if line.startswith("TUTOR_WRITE_TOOLS="))
    atlas_line = next(line for line in script.splitlines() if line.startswith("ATLAS_WRITE_TOOLS="))
    for tool in ATLAS_ONLY_WRITE_TOOLS:
        assert f'"{tool}"' in atlas_line
        assert f'"{tool}"' not in tutor_line

    plugins = config()["plugins"]
    assert plugins["load"]["paths"] == ["/opt/atlas/plugin-scope-guard"]
    assert plugins["entries"]["atlas-scope-guard"] == {"enabled": True}
    assert set(plugins["entries"]) == {
        "atlas-scope-guard",
        *(f"atlas-mcp-{scope}" for scope in AGENT_IDS),
    }


def run_gateway_entrypoint(
    tmp_path: Path,
    overrides: dict[str, str],
    *,
    tokens: dict[str, str] | None = None,
) -> dict[str, str]:
    """Run the entrypoint in a temp tree with a stub node that echoes origins."""

    openclaw_root = tmp_path / "openclaw"
    openclaw_root.mkdir()
    workspaces = tmp_path / "workspaces"
    for scope in AGENT_IDS:
        source = workspaces / scope
        source.mkdir(parents=True)
        (source / "AGENTS.md").write_text(scope, encoding="utf-8")

    script = ENTRYPOINT_PATH.read_text(encoding="utf-8")
    rewritten = script.replace("/home/node/.openclaw", str(openclaw_root)).replace(
        "/opt/atlas/workspaces", str(workspaces)
    )
    entrypoint = tmp_path / "gateway-entrypoint.sh"
    entrypoint.write_text(rewritten, encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    node = bin_dir / "node"
    node.write_text(
        "#!/bin/sh\n"
        "printf 'ATLAS_CONTROL_UI_ORIGIN=%s\\n' \"$ATLAS_CONTROL_UI_ORIGIN\"\n"
        "printf 'ATLAS_SANDBOX_ORIGIN=%s\\n' \"$ATLAS_SANDBOX_ORIGIN\"\n",
        encoding="utf-8",
    )
    node.chmod(0o755)

    token_env = tokens if tokens is not None else {"ATLAS_MCP_TOKEN": "owner-token"}
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(tmp_path),
        **token_env,
        **overrides,
    }
    result = subprocess.run(
        ["sh", str(entrypoint)],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def test_entrypoint_normalizes_explicit_origin_overrides_like_study(tmp_path: Path) -> None:
    origins = run_gateway_entrypoint(
        tmp_path,
        {
            "ATLAS_DUCKDNS_BASE": "atlas-demo.duckdns.org",
            "ATLAS_CONTROL_UI_ORIGIN": "  HTTPS://CTRL.Example.TEST/  ",
            "ATLAS_SANDBOX_ORIGIN": "Https://Sandbox.Example.Test:9443/",
        },
    )

    assert origins == {
        "ATLAS_CONTROL_UI_ORIGIN": "https://ctrl.example.test",
        "ATLAS_SANDBOX_ORIGIN": "https://sandbox.example.test:9443",
    }


def test_entrypoint_derives_origins_when_overrides_are_blank(tmp_path: Path) -> None:
    origins = run_gateway_entrypoint(
        tmp_path,
        {
            "ATLAS_DUCKDNS_BASE": "Atlas-Demo.DuckDNS.org",
            "ATLAS_CONTROL_UI_ORIGIN": "",
            "ATLAS_SANDBOX_ORIGIN": "",
        },
    )

    assert origins == {
        "ATLAS_CONTROL_UI_ORIGIN": "https://ctrl.atlas-demo.duckdns.org",
        "ATLAS_SANDBOX_ORIGIN": "https://sandbox.atlas-demo.duckdns.org",
    }


def test_entrypoint_treats_compose_derived_localhost_origins_as_loopback(
    tmp_path: Path,
) -> None:
    origins = run_gateway_entrypoint(
        tmp_path,
        {
            "ATLAS_DUCKDNS_BASE": "localhost",
            "ATLAS_CONTROL_UI_ORIGIN": "https://ctrl.localhost",
            "ATLAS_SANDBOX_ORIGIN": "https://sandbox.localhost",
        },
    )

    assert origins == {
        "ATLAS_CONTROL_UI_ORIGIN": "http://127.0.0.1:18789",
        "ATLAS_SANDBOX_ORIGIN": "http://127.0.0.1:18790",
    }


def test_entrypoint_keeps_explicit_overrides_when_base_is_localhost(tmp_path: Path) -> None:
    origins = run_gateway_entrypoint(
        tmp_path,
        {
            "ATLAS_DUCKDNS_BASE": "localhost",
            "ATLAS_CONTROL_UI_ORIGIN": "  HTTPS://CTRL.Example.TEST/  ",
            "ATLAS_SANDBOX_ORIGIN": "Https://Sandbox.Example.Test:9443/",
        },
    )

    assert origins == {
        "ATLAS_CONTROL_UI_ORIGIN": "https://ctrl.example.test",
        "ATLAS_SANDBOX_ORIGIN": "https://sandbox.example.test:9443",
    }


def test_entrypoint_writes_the_single_owner_token_to_every_scoped_bundle(
    tmp_path: Path,
) -> None:
    run_gateway_entrypoint(
        tmp_path,
        {},
        tokens={
            "ATLAS_MCP_TOKEN": "owner-token",
            **{f"ATLAS_{scope.upper()}_MCP_TOKEN": f"{scope}-legacy" for scope in AGENT_IDS},
        },
    )
    for scope in AGENT_IDS:
        bundle_path = (
            tmp_path
            / "openclaw"
            / f"workspace-{scope}"
            / ".openclaw"
            / "extensions"
            / f"atlas-mcp-{scope}"
            / ".mcp.json"
        )
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        server = bundle["mcpServers"][f"atlas-{scope}"]
        assert server["url"] == f"http://study:8000/mcp/{scope}"
        assert server["headers"]["Authorization"] == "Bearer owner-token"
        assert bundle_path.stat().st_mode & 0o777 == 0o600


def test_entrypoint_keeps_legacy_per_scope_tokens_as_a_fallback(tmp_path: Path) -> None:
    run_gateway_entrypoint(
        tmp_path,
        {},
        tokens={f"ATLAS_{scope.upper()}_MCP_TOKEN": f"{scope}-legacy" for scope in AGENT_IDS},
    )
    for scope in AGENT_IDS:
        bundle_path = (
            tmp_path
            / "openclaw"
            / f"workspace-{scope}"
            / ".openclaw"
            / "extensions"
            / f"atlas-mcp-{scope}"
            / ".mcp.json"
        )
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        server = bundle["mcpServers"][f"atlas-{scope}"]
        assert server["headers"]["Authorization"] == f"Bearer {scope}-legacy"


def test_scope_guard_blocks_cross_scope_mcp_writes_and_assessment_reads() -> None:
    source = (SCOPE_GUARD_PATH / "index.cjs").read_text(encoding="utf-8")
    manifest = json.loads((SCOPE_GUARD_PATH / "openclaw.plugin.json").read_text(encoding="utf-8"))
    package = json.loads((SCOPE_GUARD_PATH / "package.json").read_text(encoding="utf-8"))

    assert manifest["id"] == "atlas-scope-guard"
    assert package["openclaw"]["extensions"] == ["./index.cjs"]
    assert '"before_tool_call"' in source
    # The hook identifies the caller from the runtime context, and a missing
    # identity fails closed rather than allowing the call.
    assert "ctx.agentId" in source
    assert "block: true" in source
    assert "scope === agentId" in source
    # Approval decisions and durable quiz progress are ATLAS-only even through
    # the caller's own prefix.
    assert "ATLAS_ONLY_WRITE_TOOLS.has(tool)" in source

    for tool in MCP_WRITE_TOOLS | ASSESSMENT_READ_TOOLS:
        assert f'"{tool}"' in source
    # Wiki and source reads stay cross-course: the guard names no such tool.
    for tool in CROSS_COURSE_READ_TOOLS:
        assert f'"{tool}"' not in source


def test_scope_guard_runtime_allows_own_writes_and_blocks_other_scopes() -> None:
    """Exercise the hook, not just the source text.

    The gateway's merged MCP bundles expose every prefix to every agent, so this
    hook is the runtime layer that keeps a tutor from borrowing another course's
    write tool or assessment data. A source grep cannot prove the allow/block
    decisions.
    """

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--test", str(SCOPE_GUARD_PATH / "index.test.cjs")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_audit_records_agent_tool_and_message_activity() -> None:
    audit = config()["logging"]["audit"]

    assert audit["enabled"] is True
    assert audit["executionIdentity"] is True
    assert audit["messages"] in {"direct", "all"}


@pytest.mark.parametrize("agent_id", TUTOR_IDS)
def test_each_tutor_workspace_states_the_course_contract(agent_id: str) -> None:
    course = COURSES[agent_id]
    agents_md = (workspace(agent_id) / "AGENTS.md").read_text(encoding="utf-8")
    soul_md = (workspace(agent_id) / "SOUL.md").read_text(encoding="utf-8")
    identity_md = (workspace(agent_id) / "IDENTITY.md").read_text(encoding="utf-8")

    assert course["tutor"] in agents_md
    assert course["tutor"] in identity_md
    assert "tutor" in soul_md.casefold()
    assert agent_id in identity_md
    prompt = "\n".join((agents_md, soul_md, identity_md))
    folded = prompt.casefold()

    assert course["fr"] in prompt
    assert course["en"] in prompt
    # Prompt examples use the course's own starter source, never another course's.
    assert course["source_title"] in agents_md
    for other_id, other_course in COURSES.items():
        if other_id != agent_id:
            assert other_course["source_title"] not in agents_md
    if agent_id != "ada":
        assert "What is a linked list?" not in prompt
    required_words = {
        "citation_url",
        "external",
        "restricted",
        "personal",
        "shell",
        "preserve",
        "explain",
        "solve",
        "quiz",
        "review",
        "synthesis",
        "delegation",
    }
    assert required_words <= set(re.findall(r"[a-z_]+", folded))
    # The language fallback names the fully-qualified MCP tool, because a bare
    # `user_profile` is not callable in the OpenClaw tool namespace.
    assert f"atlas-{agent_id}__user_profile" in folded
    assert f"atlas-{agent_id}__sandbox_run" in folded
    # Quiz tools stay in the tutor's own prefix; ATLAS cannot generate/grade.
    for tool in (
        "quiz_get",
        "quiz_attempts",
        "quiz_progress_get",
        "quiz_generate",
        "quiz_grade",
    ):
        assert f"atlas-{agent_id}__{tool}" in folded
    assert f"atlas-{agent_id}__quiz_progress_save" not in folded
    for token in (
        "answer_key",
        "rationale",
        "pending_review",
        "quiz_progress_get",
        "quiz_attempts",
    ):
        assert token in folded
    # The delegation envelope fields are stable integration contract, unlike
    # the prose around them. Behavioral coverage lives in the live smoke.
    for field in ("course:", "question:", "mode:", "language:", "context:"):
        assert field in folded


@pytest.mark.parametrize("agent_id", TUTOR_IDS)
def test_each_tutor_workspace_states_the_prose_and_code_quiz_contract(agent_id: str) -> None:
    agents_md = (workspace(agent_id) / "AGENTS.md").read_text(encoding="utf-8")
    folded = agents_md.casefold()
    flat = " ".join(folded.split())

    for mode in ("multiple_choice", "numeric", "short_answer", "code"):
        assert mode in folded
    assert "tolerance" in folded
    assert "rubric" in folded
    assert "judge" in folded
    assert "confidence" in folded
    assert "provisional" in folded
    assert "approvals" in folded
    assert "mastery" in folded
    assert "fenced code block" in flat
    assert "strip" in folded and "fence" in folded and "language tag" in flat
    assert "raw code" in flat
    assert "study sandbox" in flat
    assert "hidden tests" in folded
    assert "raw pytest output" in flat
    assert "sandbox_run" in folded
    assert "dry run" in flat
    assert "never creates an attempt" in flat
    assert "never changes mastery" in flat
    assert "agent sandbox" in flat


def test_atlas_workspace_states_the_delegation_and_synthesis_contract() -> None:
    prompt = prompt_text("atlas")
    folded = prompt.casefold()

    for course in COURSES.values():
        assert course["fr"] in prompt
        assert course["en"] in prompt
    required_words = {
        "atlas",
        "tutor",
        "sessions_spawn",
        "sessions_yield",
        "citation_url",
        "evidence",
        "synthesis",
        "shell",
        "preserve",
        "delegation",
    }
    assert required_words <= set(re.findall(r"[a-z_]+", folded))
    assert "atlas-atlas__user_profile" in folded
    for field in ("course:", "question:", "mode:", "language:", "context:"):
        assert field in folded


def test_atlas_workspace_states_the_multiple_choice_quiz_contract() -> None:
    prompt = prompt_text("atlas")
    folded = prompt.casefold()
    flat = " ".join(folded.split())

    for tool in (
        "quiz_get",
        "quiz_attempts",
        "quiz_progress_get",
        "quiz_progress_save",
    ):
        assert f"atlas-atlas__{tool}" in folded
    assert "quiz_generate" in folded
    assert "quiz_grade" in folded
    # Setup inference/confirmation and ambiguity gate.
    assert "confirm the inferred setup in one line" in flat
    assert "genuinely ambiguous" in folded
    # Student-safe view and tutor-only generation/grading.
    assert "student-safe" in folded
    for key in ("answer_key", "starter_code", "rationale"):
        assert key in folded
    assert "never generate or grade a quiz yourself" in flat
    assert "tutor-only" in folded
    # One question at a time with a long ask_user wait, plus durable resume.
    assert "one question at a time" in flat
    assert "ask_user" in folded
    assert "timeoutseconds" in folded
    assert "900" in folded and "1800" in folded and "3600" in folded
    assert "current_item_id" in folded
    assert "saving progress never" in flat
    assert "resume" in folded
    assert "timeout" in folded and "reload" in folded and "new session" in folded
    # One final grading and full per-item report.
    assert "grade once at the end" in folded
    assert "duration_seconds" in folded
    for field in (
        "score",
        "correct/total",
        "duration",
        "submitted answer",
        "correct answer",
        "rationale",
        "citations",
        "mastery delta",
        "citation_url",
    ):
        assert field in flat
    # Attempt history snapshots and exam-critical approval gate.
    assert "attempt history" in folded
    assert "snapshot" in folded
    assert "pending_review" in folded
    assert "exam-critical" in folded
    assert "approvals" in folded


def test_atlas_workspace_states_prose_and_code_quiz_contract() -> None:
    prompt = prompt_text("atlas")
    folded = prompt.casefold()
    flat = " ".join(folded.split())

    for mode in ("multiple_choice", "numeric", "short_answer", "code"):
        assert mode in folded
    # Numeric prose questions accept a number and use the stored tolerance.
    assert "numeric" in folded
    assert "tolerance" in folded
    assert "prose" in folded
    # Short-answer prose questions are free-form and graded by rubric/judge.
    assert "free-form" in flat
    assert "rubric" in folded
    assert "judge" in folded
    assert "confidence" in folded
    # Low-confidence grades stay provisional, enter Approvals, and do not
    # change mastery until approved.
    assert "provisional" in folded
    assert "short_answer_grade" in folded
    assert "approvals" in folded
    assert "until approved" in flat
    assert "mastery_delta" in folded
    # Code answers arrive as fenced blocks; ATLAS strips the fence before the
    # tutor passes raw code to the study sandbox.
    assert "fenced code block" in flat
    assert "strip" in folded and "fence" in folded and "language tag" in flat
    assert "raw code" in flat
    assert "study sandbox" in flat
    assert "hidden tests" in folded
    assert "raw test output" in flat
    assert "sanitized" in folded
    # The OpenClaw agent sandbox never grades, and sandbox_run stays a dry run.
    assert "agent sandbox" in flat
    assert "sandbox_run" in folded
    assert "dry run" in flat
    assert "never creates an attempt" in flat
    assert "never changes mastery" in flat


def test_atlas_workspace_states_the_chat_approval_contract() -> None:
    prompt = prompt_text("atlas")
    folded = prompt.casefold()

    assert "atlas-atlas__review_status" in folded
    assert "atlas-atlas__review_decide" in folded
    assert "ask_user" in folded
    for decision in ("approve", "reject", "request changes"):
        assert decision in folded
    assert "a reason is required" in folded
    assert "current content" in folded
    assert "proposed content" in folded
    assert "audit trail" in folded
    assert "mcp.conflict" in folded
    assert 'review_error: "review.evidence_required"' in folded
    assert "block_reason" in folded
    assert "exam-critical" in folded
    assert "approvals_url" in folded
    assert "unsolicited" in folded
    assert "cron" in folded
    for agent_id in TUTOR_IDS:
        assert "review_decide" not in prompt_text(agent_id).casefold()


def test_atlas_workspace_states_the_progress_mastery_widget_contract() -> None:
    smoke = load_smoke_module()
    prompt = prompt_text("atlas")
    folded = prompt.casefold()

    assert smoke.missing_progress_prompt_contract(prompt) == []
    for token in (
        "var(--surface)",
        "var(--card)",
        "var(--text)",
        "var(--muted)",
        "var(--border)",
        "var(--accent)",
        "var(--accent-fill)",
        "var(--accent-fg)",
    ):
        assert token in folded
    assert '<section class="overview">' in prompt
    assert "<script>" in prompt
    assert "wrap or stack sections when narrow" in " ".join(folded.split())


def test_smoke_progress_prompt_contract_rejects_missing_widget_or_fallback() -> None:
    smoke = load_smoke_module()
    incomplete = (
        "Read progress_get and pin a study-mastery-overview widget with show_widget; "
        "Practice buttons use sendPrompt for a targeted quiz."
    )
    missing = smoke.missing_progress_prompt_contract(incomplete)
    for token in (
        'title: "Mastery overview"',
        "pin: true",
        'size: "lg"',
        "markdown fallback",
        "progress_card",
        "mcp.sensitivity_blocked",
        "mean mastery of that course's visible concepts",
    ):
        assert token in missing
    assert "study-mastery-overview" not in missing
    assert "sendPrompt" not in missing


def test_compose_passes_every_agent_secret_and_mounts_the_scope_guard() -> None:
    compose = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    gateway = compose["services"]["gateway"]
    environment = gateway["environment"]
    volumes = gateway["volumes"]

    assert environment["ATLAS_ROUTER_API_KEY"] == "${ATLAS_ROUTER_API_KEY:-}"
    assert environment["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    assert (
        environment["ATLAS_CONTROL_UI_ORIGIN"]
        == "${ATLAS_CONTROL_UI_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://ctrl.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert (
        environment["ATLAS_SANDBOX_ORIGIN"]
        == "${ATLAS_SANDBOX_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://sandbox.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert environment["OPENCLAW_TRUSTED_PROXIES"] == "${OPENCLAW_TRUSTED_PROXIES:-127.0.0.1}"
    assert environment["ATLAS_MCP_TOKEN"] == "${ATLAS_MCP_TOKEN:-}"
    for scope in AGENT_IDS:
        key = f"ATLAS_{scope.upper()}_MCP_TOKEN"
        assert environment[key] == f"${{{key}:-}}"
        # Workspaces are mounted as prompt sources, not as the writable agent
        # workspace: the entrypoint copies them and adds the scoped bundle into
        # the state volume so tokens never land in the repository tree.
        assert f"./docker/openclaw/workspace-{scope}:/opt/atlas/workspaces/{scope}:ro" in volumes
    for agent_id in AGENT_IDS:
        key = f"OPENCLAW_{agent_id.upper()}_MODEL"
        assert environment[key] == f"${{{key}:-atlas-reasoning}}"

    assert "./docker/openclaw.json:/home/node/.openclaw/openclaw.json:ro" in volumes
    assert "./docker/openclaw/gateway-entrypoint.sh:/opt/atlas/gateway-entrypoint.sh:ro" in volumes
    assert "./docker/openclaw/plugin-scope-guard:/opt/atlas/plugin-scope-guard:ro" in volumes
    assert gateway["command"] == ["/bin/sh", "/opt/atlas/gateway-entrypoint.sh"]


def test_env_example_documents_every_agent_secret() -> None:
    env_example = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")

    assert "ATLAS_MCP_TOKEN=" in env_example
    assert "ATLAS_ATLAS_MCP_TOKEN=" not in env_example
    for agent_id, model in DEFAULT_MODEL_ENV.items():
        assert f"{agent_id}={model}" in env_example
    assert "ATLAS_DUCKDNS_BASE=\n" in env_example
    assert "ATLAS_PUBLIC_BASE_URL=\n" in env_example
    assert "ATLAS_CONTROL_UI_ORIGIN=\n" in env_example
    assert "ATLAS_SANDBOX_ORIGIN=\n" in env_example
    assert "OPENCLAW_TRUSTED_PROXIES=127.0.0.1" in env_example
    assert "ATLAS_API_DOCS_ENABLED=false" in env_example
    assert "ATLAS_EXTRA_ALLOWED_ORIGINS=" in env_example
    assert "ATLAS_COOKIE_SECURE=auto" in env_example


def test_compose_passes_generic_public_origins_to_study_and_gateway() -> None:
    compose = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    study_env = compose["services"]["study"]["environment"]
    gateway_env = compose["services"]["gateway"]["environment"]

    assert study_env["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    assert study_env["ATLAS_PUBLIC_BASE_URL"] == "${ATLAS_PUBLIC_BASE_URL:-}"
    assert study_env["ATLAS_CONTROL_UI_ORIGIN"] == "${ATLAS_CONTROL_UI_ORIGIN:-}"
    assert study_env["ATLAS_SANDBOX_ORIGIN"] == "${ATLAS_SANDBOX_ORIGIN:-}"
    assert study_env["ATLAS_EXTRA_ALLOWED_ORIGINS"] == "${ATLAS_EXTRA_ALLOWED_ORIGINS:-}"
    assert gateway_env["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    # Compose substitutes the public origins into the container environment so
    # `docker compose exec gateway openclaw ...` also sees them, while explicit
    # overrides win and a blank base leaves the local loopback fallback.
    assert gateway_env["ATLAS_CONTROL_UI_ORIGIN"] == (
        "${ATLAS_CONTROL_UI_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://ctrl.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert gateway_env["ATLAS_SANDBOX_ORIGIN"] == (
        "${ATLAS_SANDBOX_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://sandbox.${ATLAS_DUCKDNS_BASE}}}"
    )
    legacy_prefix = "ATLAS_" + "TAIL" + "SCALE_"
    for path in (CONFIG_PATH, COMPOSE_PATH, ENV_EXAMPLE_PATH):
        assert legacy_prefix not in path.read_text(encoding="utf-8")


def test_smoke_routes_one_question_per_course_and_checks_the_delegation_audit() -> None:
    smoke = SMOKE_PATH.read_text(encoding="utf-8")

    assert "openclaw/atlas" in smoke
    assert "sessions_spawn" in smoke
    assert "mcp.tool_call" in smoke
    assert "--agent" in smoke
    for code, course in COURSES.items():
        assert code in smoke
        assert course["fr"] in smoke
    # The smoke also exercises the scoped MCP quiz loop: safe view, durable
    # resume, single final grading, history, exam-critical gate, and isolation.
    for token in (
        "quiz_generate",
        "quiz_get",
        "quiz_attempts",
        "quiz_progress_get",
        "quiz_progress_save",
        "quiz_grade",
        "review_decide",
        "answer_key",
        "starter_code",
        "rationale",
        "current_item_id",
        "pending_review",
        "mcp.forbidden_scope",
        "mastery_delta",
        "numeric",
        "short_answer",
        "tolerance",
        "provisional",
        "short_answer_grade",
        "mastery_applied",
        "sandbox_run",
        "fenced code block",
        "hidden tests",
        "dry run",
        "timeout",
        "violation",
        "progress_get",
        "mastery_get",
        "fetch_progress_snapshot",
        "verify_progress_refresh",
        "progress_widget_problem",
        "mastery_detail_problem",
        "progress_reflects_attempt",
        "practice_prompt_is_valid",
        "progress_archive_surface_problem",
        "missing_progress_prompt_contract",
        "progress archive",
        "mcp.sensitivity_blocked",
    ):
        assert token in smoke
    makefile = MAKEFILE_PATH.read_text(encoding="utf-8")
    assert "smoke-atlas:" in makefile
    assert "smoke_atlas_delegation.py" in makefile


def load_smoke_module() -> Any:
    spec = importlib.util.spec_from_file_location("smoke_atlas_delegation", SMOKE_PATH)
    assert spec is not None and spec.loader is not None
    smoke = importlib.util.module_from_spec(spec)
    # Dataclasses resolve string annotations through ``sys.modules``.
    sys.modules[spec.name] = smoke
    spec.loader.exec_module(smoke)
    return smoke


def test_smoke_counts_visible_spawn_sessions_as_delegated() -> None:
    """A visible ``sessions_spawn`` records a dashboard child session."""

    smoke = load_smoke_module()
    assert smoke.is_delegated_session_key("agent:codd:subagent:abc")
    assert smoke.is_delegated_session_key("agent:codd:dashboard:abc")
    assert not smoke.is_delegated_session_key("agent:codd:openai-user:student")
    assert not smoke.is_delegated_session_key("agent:codd:internal-session-effects:abc")
    assert not smoke.is_delegated_session_key(None)


def test_smoke_exercises_a_non_default_delegation_mode() -> None:
    """The smoke pins the envelope mode, including one solve question."""

    smoke = load_smoke_module()
    modes = {case["mode"] for case in smoke.COURSE_CASES}
    assert "solve" in modes
    assert "explain" in modes


def test_smoke_numeric_probe_stays_inside_the_stored_tolerance() -> None:
    smoke = load_smoke_module()

    probe = smoke.numeric_probe_value({"value": 3.14, "tolerance": 0.01})
    assert probe is not None
    assert abs(float(probe) - 3.14) <= 0.01
    assert smoke.numeric_probe_value({"value": 7, "tolerance": 0}) == "7"
    assert smoke.numeric_probe_value({"value": "3.14", "tolerance": 0.01}) is None
    assert smoke.numeric_probe_value({"value": 3.14, "tolerance": -0.01}) is None


def test_smoke_identifies_provisional_short_answer_grades() -> None:
    smoke = load_smoke_module()

    assert smoke.short_answer_is_provisional(
        {"high_confidence": False, "review_status": "pending", "review_item_id": "r1"}
    )
    assert not smoke.short_answer_is_provisional(
        {"high_confidence": True, "review_status": "not_required"}
    )
    assert not smoke.short_answer_is_provisional(None)


def test_smoke_verifies_sanitized_sandbox_results_and_mastery_unchanged() -> None:
    smoke = load_smoke_module()

    sanitized = {
        "status": "violation",
        "feedback": "Network access is disabled in the code sandbox.",
        "feedback_code": "violation",
        "tests_passed": 0,
        "tests_failed": 3,
        "duration_ms": 8,
    }
    assert smoke.code_sandbox_is_sanitized({"sandbox": sanitized})
    assert not smoke.code_sandbox_is_sanitized({"sandbox": {**sanitized, "output": "Traceback"}})
    assert not smoke.code_sandbox_is_sanitized(
        {"sandbox": {**sanitized, "feedback": "ATLAS_SANDBOX_VIOLATION:network"}}
    )

    before = {
        "concepts": [
            {
                "concept_id": "ada.concept.recursion",
                "mastery": 0.5,
                "attempt_count": 1,
                "last_evidence_at": "2026-01-01T00:00:00+00:00",
            }
        ]
    }
    unchanged = {
        "concepts": [
            {
                **before["concepts"][0],
                "mastery": 0.42,
            }
        ]
    }
    updated = {
        "concepts": [
            {
                **before["concepts"][0],
                "attempt_count": 2,
                "last_evidence_at": "2026-01-02T00:00:00+00:00",
            }
        ]
    }
    assert smoke.concept_state(before, "ada.concept.recursion") == before["concepts"][0]
    assert smoke.progress_evidence_snapshot(before) == smoke.progress_evidence_snapshot(unchanged)
    assert smoke.progress_evidence_snapshot(before) != smoke.progress_evidence_snapshot(updated)


def test_smoke_language_check_ignores_quoted_source_evidence() -> None:
    """A short answer must not be scored in the language of its source quote."""

    smoke = load_smoke_module()

    english = (
        'According to the "CODD smoke delegation fixture" source, a primary key '
        'uniquely identifies each row in a table (*"Une clé primaire identifie '
        'chaque ligne de façon unique"*) [CODD smoke delegation fixture, p. 1]'
        "(http://127.0.0.1:8000/sources/x?page=1&bbox=0.1)."
    )
    assert smoke.language_score(english, smoke.ENGLISH_WORDS) >= 2
    assert smoke.language_score(english, smoke.ENGLISH_WORDS) > smoke.language_score(
        english, smoke.FRENCH_WORDS
    )

    french = (
        "Dans le cours **Programmation Python & Structures de Données**, une "
        "liste chaînée stocke des nœuds reliés [ADA smoke delegation fixture, "
        "p. 1](http://127.0.0.1:8000/sources/y?page=1&bbox=0.1)."
    )
    assert smoke.language_score(french, smoke.FRENCH_WORDS) >= 2
    assert smoke.language_score(french, smoke.FRENCH_WORDS) > smoke.language_score(
        french, smoke.ENGLISH_WORDS
    )


def test_smoke_validates_progress_widget_overview_and_practice_prompts() -> None:
    smoke = load_smoke_module()
    ada = {
        "concept_id": "ada.concept.recursion",
        "label": "Recursion",
        "course": "ada",
        "alpha": 3.5,
        "beta": 2.0,
        "mastery": 0.5,
        "confidence": 0.2,
        "band": "developing",
        "last_evidence_at": None,
        "attempt_count": 0,
        "prerequisites": [],
    }
    euler = {
        **ada,
        "concept_id": "euler.concept.graphs",
        "label": "Graphs",
        "course": "euler",
        "mastery": 0.8,
    }
    payload: dict[str, Any] = {
        "course": None,
        "bands": {"weak": 0.4, "strong": 0.7},
        "concepts": [ada, euler],
        "weak_concepts": [],
        "recent_attempts": [],
        "suggested_next": {**ada, "reason": "unpracticed"},
        "last_updated_at": None,
    }

    assert smoke.course_mastery_bars(payload) == {"ada": 0.5, "euler": 0.8}
    assert smoke.progress_widget_problem(payload) is None
    assert smoke.progress_widget_problem(payload, course="ada") is not None
    missing_timestamp = {key: value for key, value in payload.items() if key != "last_updated_at"}
    assert smoke.progress_widget_problem(missing_timestamp) == "missing last_updated_at"
    bad_suggested = {**payload, "suggested_next": ada}
    assert smoke.progress_widget_problem(bad_suggested) == "suggested_next is missing a reason"
    bad_weak = {**payload, "weak_concepts": [{"label": "No id"}]}
    assert smoke.progress_widget_problem(bad_weak) is not None

    prompt = smoke.practice_prompt(ada)
    assert prompt == "Practice Recursion (ada.concept.recursion) with a targeted quiz."
    assert smoke.practice_prompt_is_valid(prompt, "ada.concept.recursion")
    assert not smoke.practice_prompt_is_valid("", "ada.concept.recursion")
    assert not smoke.practice_prompt_is_valid(
        "/Practice Recursion (ada.concept.recursion) with a targeted quiz.",
        "ada.concept.recursion",
    )
    assert not smoke.practice_prompt_is_valid(
        "Practice Other (other.concept) with a targeted quiz.",
        "ada.concept.recursion",
    )

    attempt = {
        "id": "attempt-1",
        "submitted_at": "2026-01-02T00:00:00+00:00",
    }
    refreshed = {
        **payload,
        "recent_attempts": [{"id": "attempt-1"}],
        "last_updated_at": "2026-01-02T00:00:00+00:00",
    }
    assert smoke.progress_reflects_attempt(refreshed, attempt)
    assert not smoke.progress_reflects_attempt(payload, attempt)
    assert not smoke.progress_reflects_attempt(
        refreshed,
        {**attempt, "submitted_at": "2026-01-03T00:00:00+00:00"},
    )


def test_smoke_validates_mastery_drilldown_and_absent_progress_archive(tmp_path: Path) -> None:
    smoke = load_smoke_module()
    concept = {
        "concept_id": "ada.concept.recursion",
        "label": "Recursion",
        "course": "ada",
        "mastery": 0.5,
        "confidence": 0.2,
        "band": "developing",
        "prerequisites": [],
        "prerequisite_of": [],
        "supporting_attempts": [
            {
                "id": "attempt-1",
                "items": [
                    {
                        "item_id": "item-1",
                        "prompt": "What is recursion?",
                        "is_correct": True,
                        "score": 1.0,
                    }
                ],
            }
        ],
    }
    detail = {"concept": concept}
    assert smoke.mastery_detail_problem(detail, concept_id="ada.concept.recursion") is None
    assert (
        smoke.mastery_detail_problem(
            detail,
            concept_id="ada.concept.recursion",
            attempt_id="attempt-1",
        )
        is None
    )
    assert smoke.mastery_detail_problem(detail, concept_id="ada.concept.other") is not None
    assert (
        smoke.mastery_detail_problem(
            detail,
            concept_id="ada.concept.recursion",
            attempt_id="attempt-missing",
        )
        is not None
    )
    bad_confidence = {"concept": {**concept, "confidence": 2.0}}
    assert (
        smoke.mastery_detail_problem(bad_confidence, concept_id="ada.concept.recursion") is not None
    )

    clean_root = tmp_path / "clean"
    clean_src = clean_root / "frontend" / "src"
    clean_src.mkdir(parents=True)
    (clean_src / "App.tsx").write_text('<Route path="/progress" />', encoding="utf-8")
    assert smoke.progress_archive_surface_problem(clean_root) is None

    archive_src = tmp_path / "archive" / "frontend" / "src" / "pages"
    archive_src.mkdir(parents=True)
    (archive_src / "ProgressArchivePage.tsx").write_text(
        "export function ProgressArchive() { return null; }",
        encoding="utf-8",
    )
    problem = smoke.progress_archive_surface_problem(tmp_path / "archive")
    assert problem is not None
    assert "ProgressArchivePage.tsx" in problem
    assert "ProgressArchive" in problem
