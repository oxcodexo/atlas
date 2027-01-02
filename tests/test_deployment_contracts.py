"""Contract tests for the VPS public ingress with DuckDNS and Caddy.

The deployment is configuration: a mistake in Compose, the Caddyfile, public
origins, or operator docs can expose internal endpoints or break login over
HTTPS. These tests pin the public edge allowlist, certificate storage,
forwarded headers, rate limits, loopback-only application services, and the
operations/ADR documentation without starting the stack.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE_PATH = ROOT / "compose.yaml"
COMPOSE_DEV_PATH = ROOT / "compose.dev.yaml"
DOCKERFILE_PATH = ROOT / "Dockerfile"
ENV_EXAMPLE_PATH = ROOT / ".env.example"
CADDY_DOCKERFILE_PATH = ROOT / "docker" / "caddy" / "Dockerfile"
CADDYFILE_PATH = ROOT / "docker" / "caddy" / "Caddyfile"
SITES_CADDYFILE_PATH = ROOT / "docker" / "caddy" / "sites.caddy"
OPENCLAW_CONFIG_PATH = ROOT / "docker" / "openclaw.json"
OPENCLAW_ENTRYPOINT_PATH = ROOT / "docker" / "openclaw" / "gateway-entrypoint.sh"
OPERATIONS_PATH = ROOT / "docs" / "operations.md"
README_PATH = ROOT / "README.md"
GLOSSARY_PATH = ROOT / "GLOSSARY.md"
MAKEFILE_PATH = ROOT / "Makefile"
ADR_DIR = ROOT / "docs" / "adr"
SITE_ADDRESSES = {
    "study": "study.{$ATLAS_DUCKDNS_BASE:localhost}",
    "mcp": "mcp.{$ATLAS_DUCKDNS_BASE:localhost}",
    "auth": "auth.{$ATLAS_DUCKDNS_BASE:localhost}",
    "ctrl": "ctrl.{$ATLAS_DUCKDNS_BASE:localhost}",
    "sandbox": "sandbox.{$ATLAS_DUCKDNS_BASE:localhost}",
    "9router": "9router.{$ATLAS_DUCKDNS_BASE:localhost}",
}


def compose() -> dict[str, Any]:
    return yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))


def caddyfile_text() -> str:
    return CADDYFILE_PATH.read_text(encoding="utf-8")


def sites_caddyfile_text() -> str:
    return SITES_CADDYFILE_PATH.read_text(encoding="utf-8")


def all_caddyfile_text() -> str:
    return f"{caddyfile_text()}\n{sites_caddyfile_text()}"


def parse_caddy_blocks(text: str) -> dict[str, str]:
    """Split top-level Caddyfile blocks (global, snippets, and site blocks)."""

    blocks: dict[str, str] = {}
    current_key: str | None = None
    depth = 0
    collected: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if current_key is None:
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.endswith("{"):
                key = stripped[:-1].strip() or "global"
                current_key = key
                depth = line.count("{") - line.count("}")
                collected = [line]
            continue
        collected.append(line)
        depth += line.count("{") - line.count("}")
        if depth == 0:
            blocks[current_key] = "\n".join(collected)
            current_key = None
            collected = []
    assert current_key is None, f"unclosed Caddyfile block: {current_key}"
    return blocks


def caddy_blocks() -> dict[str, str]:
    """Return the top-level blocks of the standalone Caddyfile only."""

    return parse_caddy_blocks(caddyfile_text())


def sites_caddy_blocks() -> dict[str, str]:
    """Return the top-level blocks of the import-safe sites.caddy file."""

    return parse_caddy_blocks(sites_caddyfile_text())


def all_caddy_blocks() -> dict[str, str]:
    main = caddy_blocks()
    sites = sites_caddy_blocks()
    assert not set(main) & set(sites), set(main) & set(sites)
    return {**main, **sites}


def site_block(name: str) -> str:
    blocks = all_caddy_blocks()
    address = SITE_ADDRESSES[name]
    assert address in blocks, f"missing Caddy site block for {address}"
    return blocks[address]


def matcher_paths(block: str, matcher_name: str) -> set[str]:
    line = next(
        (line.strip() for line in block.splitlines() if f"@{matcher_name} path " in line),
        None,
    )
    assert line is not None, f"missing @{matcher_name} path matcher"
    return set(line.split()[2:])


def test_compose_adds_caddy_edge_on_edge_network_with_persistent_storage() -> None:
    config = compose()
    caddy = config["services"]["caddy"]

    assert caddy["build"]["context"] == "."
    assert caddy["build"]["dockerfile"] == "docker/caddy/Dockerfile"
    assert caddy["profiles"] == ["public"]
    assert caddy["networks"] == ["edge"]
    assert set(caddy["ports"]) == {"80:80", "443:443"}
    assert caddy["environment"]["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-localhost}"
    assert "./docker/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" in caddy["volumes"]
    assert "./docker/caddy/sites.caddy:/etc/caddy/sites.caddy:ro" in caddy["volumes"]
    assert "caddy-data:/data" in caddy["volumes"]
    assert "caddy-config:/config" in caddy["volumes"]
    assert "caddy-data" in config["volumes"]
    assert "caddy-config" in config["volumes"]
    assert "edge" in config["networks"]


def test_caddy_has_no_dependencies_and_only_study_builds_shared_image() -> None:
    services = compose()["services"]
    caddy = services["caddy"]

    # Caddy must stay outside the application dependency graph so
    # `docker compose up -d --build caddy` selects only the edge image.
    assert "depends_on" not in caddy
    assert services["study"]["build"] == {
        "context": ".",
        "dockerfile": "Dockerfile",
    }
    assert services["study"]["image"] == "atlas-study:0.1.0"
    for name in ("migrate", "worker"):
        assert services[name]["image"] == "atlas-study:0.1.0"
        assert "build" not in services[name], name


def test_makefile_builds_study_and_sandbox_sequentially_and_isolates_caddy() -> None:
    makefile = MAKEFILE_PATH.read_text(encoding="utf-8")

    assert "build-study:" in makefile
    assert "$(COMPOSE) build study" in makefile
    assert "build-sandbox:" in makefile
    assert "$(COMPOSE) build sandbox" in makefile
    assert "build-caddy:" in makefile
    assert "$(COMPOSE) build caddy" in makefile
    assert "up: init build" in makefile
    assert "$(COMPOSE) up -d --no-build\n" in makefile
    assert "$(COMPOSE) up --build" not in makefile
    assert "caddy-up: init build-caddy" in makefile
    assert "$(COMPOSE) up -d --no-build caddy" in makefile


def test_dockerfile_installs_project_without_resyncing_dependencies() -> None:
    dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")

    assert dockerfile.count("uv sync --frozen --no-dev") == 1
    assert "uv sync --frozen --no-dev --no-install-project" in dockerfile
    assert "uv pip install --python /app/.venv/bin/python --no-deps ." in dockerfile
    assert "uv sync --frozen --no-dev --no-editable" not in dockerfile
    # Install from a build-local hardlinked cache and delete it in the same
    # layer so dependency files are not duplicated at peak build time or left
    # in the builder cache.
    assert "--link-mode hardlink" in dockerfile
    assert "--cache-dir /tmp/uv-cache" in dockerfile
    assert "rm -rf /tmp/uv-cache" in dockerfile
    # Keep the image-size cleanup that removes tests and torch build headers.
    assert "find /app/.venv -type d -name tests -prune -exec rm -rf {} +" in dockerfile
    assert "/app/.venv/lib/python3.13/site-packages/torch/include" in dockerfile


def test_operations_and_readme_cover_disk_constrained_build_and_recovery() -> None:
    docs = OPERATIONS_PATH.read_text(encoding="utf-8")
    readme = README_PATH.read_text(encoding="utf-8")

    for phrase in (
        "### Building images on a disk-constrained VPS",
        "docker compose build study",
        "docker compose build sandbox",
        "docker compose build caddy",
        "docker compose up -d --no-build",
        "docker compose up -d --no-build caddy",
        "make caddy-up",
        "No space left on device (os error 28)",
        "df -h /",
        "docker system df",
        "docker builder prune -f --min-free-space=5g",
        "docker image prune -f",
        "docker compose down -v",
        "docker volume prune",
        "--no-build",
        "#### When the builder prune reports 0B reclaimable",
        "docker buildx ls",
        "docker buildx du",
        "docker buildx prune --builder default -af",
        "Reclaimable: 0B",
        "docker info --format 'live-restore={{.LiveRestoreEnabled}}'",
        "sudo systemctl restart docker",
        "docker image prune -af",
        "docker load",
        "Docker's `data-root`",
        "prebuilt Caddy 2.11.9 custom binary",
        "github.com/mholt/caddy-ratelimit@v0.1.0",
        "caddyserver.com",
        "SHA-256",
        "linux/amd64",
        "linux/arm64",
        "linux/arm/v7",
        "http.handlers.rate_limit",
        "curl --retry",
        "Go toolchain",
    ):
        assert phrase in docs, phrase

    for phrase in (
        "docker compose build caddy",
        "docker compose up -d --no-build caddy",
        "No space left on device (os error 28)",
        "building-images-on-a-disk-constrained-vps",
        "prebuilt Caddy",
        "caddy-ratelimit@v0.1.0",
        "SHA-256",
        "Go build cache",
    ):
        assert phrase in readme, phrase


def test_only_caddy_publishes_public_host_ports_and_other_ports_stay_loopback() -> None:
    services = compose()["services"]
    published: list[str] = []
    for name, service in services.items():
        assert "network_mode" not in service, name
        for mapping in service.get("ports", []):
            assert isinstance(mapping, str), (name, mapping)
            if name == "caddy":
                continue
            assert mapping.startswith("127.0.0.1:"), (name, mapping)
            published.append(mapping)

    assert "127.0.0.1:8000:8000" in published
    assert "127.0.0.1:18789:18789" in published
    # Dashboard widgets load from OpenClaw's dedicated sandbox listener on
    # Gateway port + 1. Without the loopback publication every pinned widget
    # card fails authorization after its refresh attempts.
    assert "127.0.0.1:18790:18790" in published
    assert "127.0.0.1:20128:20128" in published
    assert {"80:80", "443:443"} == set(services["caddy"]["ports"])
    assert "ports" not in services["router"] or services["router"]["ports"] == [
        "127.0.0.1:20128:20128"
    ]
    assert "ports" not in services["db"]
    assert "ports" not in services["worker"]
    assert "ports" not in services["sandbox"]


def test_caddy_image_uses_verified_prebuilt_binary_with_rate_limit_plugin() -> None:
    dockerfile = CADDY_DOCKERFILE_PATH.read_text(encoding="utf-8")

    # Use the pinned official runtime base directly with a prebuilt custom
    # binary instead of compiling Caddy and its Go modules on every build.
    assert "caddy:2.11.9-alpine" in dockerfile
    assert "@sha256:" in dockerfile
    assert "caddy:2.11.9-builder-alpine" not in dockerfile
    assert "xcaddy build" not in dockerfile
    assert "COPY --from=builder" not in dockerfile

    # Pin the official Caddy download API, exact Caddy/plugin versions, and
    # architecture-specific artifact checksums.
    assert (
        "https://caddyserver.com/api/download?os=linux&arch=amd64"
        "&p=github.com/mholt/caddy-ratelimit@v0.1.0" in dockerfile
    )
    assert "https://caddyserver.com/api/download?os=linux&arch=arm64" in dockerfile
    assert "https://caddyserver.com/api/download?os=linux&arch=arm&arm=7" in dockerfile
    assert "github.com/mholt/caddy-ratelimit@v0.1.0" in dockerfile
    for checksum in (
        "b2fa96a01129c5bcb46ed6ec465c16c8c4473bb7ff54c2ff1d48115ab271505c",
        "71997c3ef4492d49edfe413937433549dfa4e8b27b33c5f9fd9cc6c85706c95c",
        "a86961d2fd8628617fe599654e5ffb9b380ed61efa32bb0ce169ccaeb250bc48",
    ):
        assert checksum in dockerfile
    assert "sha256sum -c -" in dockerfile
    assert "curl --fail" in dockerfile
    assert "--retry 5" in dockerfile

    # Keep build-time version, module, and capability verification.
    assert "test \"$(caddy version | cut -d' ' -f1)\" = 'v2.11.9'" in dockerfile
    assert "setcap cap_net_bind_service=+p /usr/bin/caddy" in dockerfile
    assert "caddy list-modules | grep -q '^http.handlers.rate_limit$'" in dockerfile


def test_caddyfile_configures_duckdns_hosts_cert_storage_and_closed_fallbacks() -> None:
    blocks = all_caddy_blocks()
    main_blocks = caddy_blocks()
    caddyfile = all_caddyfile_text()

    assert "admin off" in main_blocks["global"]
    assert "storage file_system /data" in main_blocks["global"]
    for name in SITE_ADDRESSES:
        assert SITE_ADDRESSES[name] in blocks, name
        assert SITE_ADDRESSES[name].endswith(".{$ATLAS_DUCKDNS_BASE:localhost}")

    assert "respond 404" in main_blocks["http://"]
    assert "respond 404" in main_blocks["https://"]
    assert "http://study.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "http://mcp.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "http://auth.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "http://ctrl.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "http://sandbox.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "http://9router.{$ATLAS_DUCKDNS_BASE:localhost}" in blocks
    assert "reverse_proxy router:20128" in site_block("9router")
    assert not re.search(r"(?m)^\s*router\.", caddyfile)
    assert "*.duckdns.org" not in caddyfile


def test_sites_caddyfile_is_import_safe_without_global_options_or_catch_alls() -> None:
    sites = sites_caddyfile_text()
    blocks = sites_caddy_blocks()

    # A shared edge Caddyfile already has its own global block and may serve
    # other domains, so sites.caddy must not define global options or catch-all
    # site addresses that would intercept those sites.
    assert "global" not in blocks
    assert "http://" not in blocks
    assert "https://" not in blocks
    assert "admin off" not in sites
    assert "storage file_system" not in sites
    assert "tls internal" not in sites
    assert not re.search(r"(?m)^\s*\{\s*$", sites)
    assert not re.search(r"(?m)^\s*https?://\s*\{", sites)

    expected = {
        "(security_headers)",
        "(frame_deny)",
        "(strip_forwarded_headers)",
        "(proxy_headers)",
        *SITE_ADDRESSES.values(),
        *(f"http://{address}" for address in SITE_ADDRESSES.values()),
    }
    assert set(blocks) == expected


def test_caddyfile_imports_sites_and_keeps_catch_alls_only_in_standalone_file() -> None:
    main = caddyfile_text()
    main_blocks = caddy_blocks()
    sites_blocks = sites_caddy_blocks()

    assert re.search(r"(?m)^import\s+/etc/caddy/sites\.caddy\s*$", main)
    assert set(main_blocks) == {"global", "http://", "https://"}
    assert "respond 404" in main_blocks["http://"]
    assert "respond 404" in main_blocks["https://"]
    assert "tls internal" in main_blocks["https://"]

    for address in SITE_ADDRESSES.values():
        assert address in sites_blocks
        assert address not in main_blocks
        redirect = f"http://{address}"
        assert redirect in sites_blocks
        assert redirect not in main_blocks


def test_caddyfile_has_security_headers_and_no_frame_denial_for_sandbox() -> None:
    blocks = all_caddy_blocks()
    headers = blocks["(security_headers)"]
    for header in (
        "Strict-Transport-Security",
        "X-Content-Type-Options",
        "Referrer-Policy",
        "Permissions-Policy",
        "-Server",
    ):
        assert header in headers
    assert "X-Frame-Options" in blocks["(frame_deny)"]

    for name in ("study", "mcp", "auth", "ctrl", "9router"):
        block = site_block(name)
        assert "import security_headers" in block
        assert "import frame_deny" in block

    sandbox = site_block("sandbox")
    assert "import security_headers" in sandbox
    assert "frame_deny" not in sandbox
    assert "X-Frame-Options" not in sandbox
    assert "frame-ancestors" not in sandbox
    assert "Content-Security-Policy" not in sandbox


def test_caddyfile_strips_spoofed_headers_and_forwards_host_scheme_and_client_ip() -> None:
    blocks = all_caddy_blocks()
    strip = blocks["(strip_forwarded_headers)"]
    for header in (
        "-Forwarded",
        "-X-Forwarded-For",
        "-X-Forwarded-Host",
        "-X-Forwarded-Proto",
        "-X-Real-IP",
    ):
        assert f"request_header {header}" in strip

    proxy = blocks["(proxy_headers)"]
    assert "header_up Host {host}" in proxy
    assert "header_up X-Forwarded-Proto https" in proxy
    assert "header_up X-Real-IP {remote_host}" in proxy
    assert "header_up X-Forwarded-For" not in proxy

    for name in SITE_ADDRESSES:
        block = site_block(name)
        assert "import strip_forwarded_headers" in block
        assert "import proxy_headers" in block


def test_caddyfile_study_host_allowlist_blocks_mcp_and_api_docs() -> None:
    study = site_block("study")
    blocked = matcher_paths(study, "blocked")
    allowed = matcher_paths(study, "study_allowed")

    for path in ("/mcp", "/mcp/*", "/docs", "/docs/*", "/redoc", "/redoc/*", "/openapi.json"):
        assert path in blocked
        assert path not in allowed

    for path in (
        "/",
        "/login",
        "/connect",
        "/assets/*",
        "/api/*",
        "/health",
        "/sources",
        "/sources/*",
        "/wiki",
        "/wiki/*",
        "/system",
        "/system/*",
        "/settings",
    ):
        assert path in allowed, path

    assert "handle @blocked" in study
    assert "handle @study_allowed" in study
    assert "handle {\n\t\trespond 404" in study
    assert "reverse_proxy study:8000" in study
    assert "import proxy_headers" in study

    login_block = study[study.index("handle /api/auth/login") : study.index("@study_allowed")]
    assert "rate_limit" in login_block
    assert "key {http.request.remote.host}" in login_block
    assert "window 1m" in login_block
    assert "events 10" in login_block


def test_caddyfile_mcp_and_auth_hosts_route_only_exact_oauth_paths() -> None:
    mcp = site_block("mcp")
    assert matcher_paths(mcp, "mcp_allowed") == {
        "/mcp",
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    }
    assert "/mcp/*" not in mcp
    assert "reverse_proxy study:8000" in mcp
    assert "handle @mcp_allowed" in mcp
    assert "handle {\n\t\trespond 404" in mcp

    auth = site_block("auth")
    assert matcher_paths(auth, "auth_allowed") == {
        "/.well-known/oauth-authorization-server",
        "/.well-known/openid-configuration",
        "/authorize",
        "/consent",
        "/token",
        "/register",
    }
    assert "/revoke" not in auth
    assert "reverse_proxy study:8000" in auth
    assert "handle @auth_allowed" in auth
    assert "handle {\n\t\trespond 404" in auth
    assert "rate_limit" in auth
    assert "key {http.request.remote.host}" in auth


def test_caddyfile_control_ui_and_sandbox_proxy_gateway_with_rate_limit() -> None:
    ctrl = site_block("ctrl")
    assert "reverse_proxy gateway:18789" in ctrl
    assert "rate_limit" in ctrl
    assert "key {http.request.remote.host}" in ctrl
    assert "window 1m" in ctrl
    assert "WebSocket" in ctrl

    sandbox = site_block("sandbox")
    assert "reverse_proxy gateway:18790" in sandbox
    assert "gateway:18789" not in sandbox
    assert "rate_limit" not in sandbox


def test_caddyfile_9router_host_exposes_dashboard_and_blocks_model_api_paths() -> None:
    router = site_block("9router")
    blocked = matcher_paths(router, "router_model_api")

    assert blocked == {
        "/v1",
        "/v1/*",
        "/v1beta",
        "/v1beta/*",
        "/api/v1",
        "/api/v1/*",
        "/api/v1beta",
        "/api/v1beta/*",
        "/responses",
        "/responses/*",
        "/codex",
        "/codex/*",
        "/systemone",
        "/systemone/*",
    }
    assert "handle @router_model_api" in router
    assert "respond 404" in router
    assert "reverse_proxy router:20128" in router
    assert router.count("reverse_proxy router:20128") == 2
    assert "import proxy_headers" in router
    assert "rate_limit" in router
    assert "zone router_login" in router
    assert "events 10" in router
    assert "zone router_dashboard" in router
    assert "events 300" in router
    assert "key {http.request.remote.host}" in router
    assert "WebSocket" in router

    login_block = router[router.index("handle /api/auth/login") : router.index("handle {")]
    assert "zone router_login" in login_block
    assert "events 10" in login_block
    assert "reverse_proxy router:20128" in login_block

    dashboard_block = router[router.index("handle {") :]
    assert "zone router_dashboard" in dashboard_block
    assert "events 300" in dashboard_block
    assert "reverse_proxy router:20128" in dashboard_block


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


def test_compose_wires_duckdns_base_and_derived_origins_to_services() -> None:
    services = compose()["services"]
    study_env = services["study"]["environment"]
    worker_env = services["worker"]["environment"]
    gateway_env = services["gateway"]["environment"]

    assert study_env["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    assert study_env["ATLAS_PUBLIC_BASE_URL"] == "${ATLAS_PUBLIC_BASE_URL:-}"
    assert study_env["ATLAS_MCP_ORIGIN"] == "${ATLAS_MCP_ORIGIN:-}"
    assert study_env["ATLAS_AUTH_ORIGIN"] == "${ATLAS_AUTH_ORIGIN:-}"
    assert study_env["ATLAS_CONTROL_UI_ORIGIN"] == "${ATLAS_CONTROL_UI_ORIGIN:-}"
    assert study_env["ATLAS_SANDBOX_ORIGIN"] == "${ATLAS_SANDBOX_ORIGIN:-}"
    assert study_env["ATLAS_API_DOCS_ENABLED"] == "${ATLAS_API_DOCS_ENABLED:-false}"
    assert worker_env["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    assert worker_env["ATLAS_PUBLIC_BASE_URL"] == "${ATLAS_PUBLIC_BASE_URL:-}"
    assert gateway_env["ATLAS_DUCKDNS_BASE"] == "${ATLAS_DUCKDNS_BASE:-}"
    assert gateway_env["ATLAS_CONTROL_UI_ORIGIN"] == (
        "${ATLAS_CONTROL_UI_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://ctrl.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert gateway_env["ATLAS_SANDBOX_ORIGIN"] == (
        "${ATLAS_SANDBOX_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://sandbox.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert gateway_env["OPENCLAW_TRUSTED_PROXIES"] == "${OPENCLAW_TRUSTED_PROXIES:-127.0.0.1}"

    config_text = OPENCLAW_CONFIG_PATH.read_text(encoding="utf-8")
    assert "${ATLAS_CONTROL_UI_ORIGIN}" in config_text
    assert "${ATLAS_SANDBOX_ORIGIN}" in config_text
    assert '"trustedProxies"' in config_text
    assert "${OPENCLAW_TRUSTED_PROXIES}" in config_text


def test_gateway_compose_derives_public_origins_for_exec_cli() -> None:
    gateway_env = compose()["services"]["gateway"]["environment"]

    # `docker compose exec gateway openclaw ...` does not run the entrypoint, so
    # Compose must put the derived public origins in the container environment.
    # Explicit overrides win; a blank base stays blank for the local fallback.
    assert gateway_env["ATLAS_CONTROL_UI_ORIGIN"] == (
        "${ATLAS_CONTROL_UI_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://ctrl.${ATLAS_DUCKDNS_BASE}}}"
    )
    assert gateway_env["ATLAS_SANDBOX_ORIGIN"] == (
        "${ATLAS_SANDBOX_ORIGIN:-${ATLAS_DUCKDNS_BASE:+https://sandbox.${ATLAS_DUCKDNS_BASE}}}"
    )


def test_gateway_entrypoint_derives_public_origins_from_duckdns_base() -> None:
    script = OPENCLAW_ENTRYPOINT_PATH.read_text(encoding="utf-8")
    subprocess.run(["sh", "-n", str(OPENCLAW_ENTRYPOINT_PATH)], check=True)

    assert "ATLAS_DUCKDNS_BASE" in script
    assert "ctrl." in script
    assert "sandbox." in script
    assert "https://" in script
    assert "http://127.0.0.1:18789" in script
    assert "http://127.0.0.1:18790" in script
    assert "export ATLAS_CONTROL_UI_ORIGIN" in script
    assert "export ATLAS_SANDBOX_ORIGIN" in script
    assert "${ATLAS_CONTROL_UI_ORIGIN:-}" not in script  # never trust an empty shell default
    assert "${ATLAS_SANDBOX_ORIGIN:-}" not in script


def test_env_example_documents_duckdns_and_derived_origins_without_secrets() -> None:
    env_example = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")

    assert "ATLAS_DUCKDNS_BASE=\n" in env_example
    assert "ATLAS_PUBLIC_BASE_URL=\n" in env_example
    assert "ATLAS_MCP_ORIGIN=\n" in env_example
    assert "ATLAS_AUTH_ORIGIN=\n" in env_example
    assert "ATLAS_CONTROL_UI_ORIGIN=\n" in env_example
    assert "ATLAS_SANDBOX_ORIGIN=\n" in env_example
    assert "OPENCLAW_TRUSTED_PROXIES=127.0.0.1" in env_example
    assert "ATLAS_API_DOCS_ENABLED=false" in env_example
    assert "ATLAS_EXTRA_ALLOWED_ORIGINS=" in env_example
    assert "ATLAS_COOKIE_SECURE=auto" in env_example
    assert "duckdns.org" in env_example.casefold()
    assert "duckdns token" not in env_example.casefold()


def test_operations_docs_cover_vps_duckdns_caddy_ssh_and_verification() -> None:
    docs = OPERATIONS_PATH.read_text(encoding="utf-8")

    assert "## Public deployment with DuckDNS and Caddy" in docs
    for phrase in (
        "ATLAS_DUCKDNS_BASE",
        "https://www.duckdns.org/update?domains=",
        "<YOUR_DUCKDNS_TOKEN>",
        "TCP 80",
        "TCP 443",
        "ufw allow 80/tcp",
        "ufw allow 443/tcp",
        "docker compose up -d caddy",
        "https://study.atlas-demo.duckdns.org",
        "https://mcp.atlas-demo.duckdns.org/mcp",
        "https://auth.atlas-demo.duckdns.org",
        "https://ctrl.atlas-demo.duckdns.org",
        "https://sandbox.atlas-demo.duckdns.org",
        "https://9router.atlas-demo.duckdns.org",
        "for host in study mcp auth ctrl sandbox 9router",
        "docker compose up -d --force-recreate study worker gateway",
        "ATLAS_PUBLIC_BASE_URL",
        "ATLAS_MCP_ORIGIN",
        "ATLAS_AUTH_ORIGIN",
        "ATLAS_CONTROL_UI_ORIGIN",
        "ATLAS_SANDBOX_ORIGIN",
        "OPENCLAW_TRUSTED_PROXIES",
        "gateway.trustedProxies",
        "proxy_attribution_required",
        "allowRealIpFallback",
        (
            "docker inspect central-caddy --format '{{range $name, $network := "
            '.NetworkSettings.Networks}}{{if eq $name "atlas_edge"}}'
            "{{$network.IPAddress}}{{end}}{{end}}'"
        ),
        "docker network inspect atlas_edge --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}'",
        "ssh -L 8000:127.0.0.1:8000",
        "ssh -L 20128:127.0.0.1:20128",
        "9Router",
        "Changing hostnames",
        "Verification checklist",
        "/mcp/ada",
        "/openapi.json",
        "/api/config",
        "Strict-Transport-Security",
        "### Co-hosting Atlas through an existing Caddy edge",
        "import /etc/caddy/sites.caddy",
        "atlas_edge",
        "atlas-caddy:0.1.0",
        "sites.caddy",
        "central Caddyfile",
        "catch-all",
        "existing certificate",
        "Do not start the Atlas `caddy` service",
    ):
        assert phrase in docs, phrase
    assert "/revoke" not in docs
    assert "docker compose port study 8000" not in docs
    assert ("tail" + "scale") not in docs.casefold()


def test_readme_and_glossary_describe_public_caddy_topology() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    glossary = GLOSSARY_PATH.read_text(encoding="utf-8")

    for phrase in (
        "DuckDNS",
        "Caddy",
        "https://study.",
        "https://9router.",
        "https://9router.<ATLAS_DUCKDNS_BASE>",
        "http://router:20128/v1",
        "docs/operations.md",
        "sites.caddy",
        "atlas_edge",
        "import /etc/caddy/sites.caddy",
        "Co-hosting Atlas through an existing Caddy edge",
        "OPENCLAW_TRUSTED_PROXIES",
        "proxy_attribution_required",
        "OpenClaw Gateway trusted proxies",
    ):
        assert phrase in readme, phrase
    assert ("tail" + "scale") not in readme.casefold()

    for term in (
        "**Caddy edge**",
        "**DuckDNS base**",
        "**Public origin**",
        "**Friend MCP endpoint**",
        "**Friend API key**",
        "**OAuth authorization server**",
    ):
        assert term in glossary, term
    assert ("ATLAS_" + "TAIL" + "SCALE_") not in glossary
    assert ("tail" + "scale") not in glossary.casefold()
    assert "9Router" in glossary
    assert "127.0.0.1:20128" in glossary
    assert "https://9router.<base>" in glossary
    assert "http://router:20128/v1" in glossary
    assert "six public" in glossary


def test_adr_0018_records_public_topology_and_amends_previous_adrs() -> None:
    adrs = sorted(ADR_DIR.glob("0018-*.md"))
    assert len(adrs) == 1, adrs
    adr = adrs[0].read_text(encoding="utf-8")
    folded = adr.casefold()

    for phrase in (
        "duckdns",
        "caddy",
        "let's encrypt",
        "http-01",
        "study.",
        "mcp.",
        "auth.",
        "ctrl.",
        "sandbox.",
        "9router",
        "loopback",
        "adr-0001",
        "adr-0004",
        "adr-0016",
        "rate limit",
        "strict-transport-security",
    ):
        assert phrase in folded, phrase
    assert ("tail" + "scale") not in folded

    for name in ("0001-", "0015-", "0016-"):
        matches = sorted(ADR_DIR.glob(f"{name}*.md"))
        assert len(matches) == 1, name
        text = matches[0].read_text(encoding="utf-8")
        assert "ADR-0018" in text, name


def test_adr_0020_amends_router_dashboard_exposure_without_publishing_model_api() -> None:
    matches = sorted(ADR_DIR.glob("0020-*.md"))
    assert len(matches) == 1, matches
    adr = matches[0].read_text(encoding="utf-8")
    folded = adr.casefold()

    for phrase in (
        "9router.<base>",
        "adr-0004",
        "adr-0018",
        "http://router:20128/v1",
        "x-forwarded-proto",
        "secure",
        "404",
        "/v1",
        "/api/v1",
        "/v1beta",
        "/api/v1beta",
        "/responses",
        "/codex",
        "/systemone",
        "rate limit",
        "loopback",
    ):
        assert phrase in folded, phrase
    assert ("tail" + "scale") not in folded

    for name in ("0004-", "0018-"):
        matches = sorted(ADR_DIR.glob(f"{name}*.md"))
        assert len(matches) == 1, name
        text = matches[0].read_text(encoding="utf-8")
        assert "ADR-0020" in text, name


def test_legacy_private_overlay_ingress_references_are_removed() -> None:
    legacy_terms = ("tail" + "scale", "tail" + "net")
    scan_paths = [
        README_PATH,
        GLOSSARY_PATH,
        COMPOSE_PATH,
        COMPOSE_DEV_PATH,
        ENV_EXAMPLE_PATH,
        DOCKERFILE_PATH,
        OPENCLAW_CONFIG_PATH,
        OPENCLAW_ENTRYPOINT_PATH,
        OPERATIONS_PATH,
        *sorted(ADR_DIR.glob("*.md")),
        *sorted((ROOT / "src").rglob("*.py")),
        *sorted((ROOT / "tests").rglob("*.py")),
        *sorted((ROOT / "scripts").glob("*.sh")),
        *sorted((ROOT / "docker").rglob("*")),
        *sorted((ROOT / "frontend" / "src").rglob("*.ts")),
        *sorted((ROOT / "frontend" / "src").rglob("*.tsx")),
    ]
    for path in scan_paths:
        if not path.is_file() or path == CADDYFILE_PATH:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").casefold()
        for term in legacy_terms:
            assert term not in text, f"{term!r} remains in {path.relative_to(ROOT)}"

    legacy_script = ROOT / "scripts" / ("tail" + "scale-serve.sh")
    assert not legacy_script.exists()
    legacy_prefix = "ATLAS_" + "TAIL" + "SCALE_"
    assert legacy_prefix not in ENV_EXAMPLE_PATH.read_text(encoding="utf-8")


def test_adr_0021_documents_cohosted_existing_caddy_mode() -> None:
    matches = sorted(ADR_DIR.glob("0021-*.md"))
    assert len(matches) == 1, matches
    adr = matches[0].read_text(encoding="utf-8")
    folded = adr.casefold()

    for phrase in (
        "co-host",
        "sites.caddy",
        "admin off",
        "import /etc/caddy/sites.caddy",
        "atlas-caddy:0.1.0",
        "caddy-ratelimit",
        "atlas_edge",
        "study",
        "gateway",
        "router",
        "atlas_duckdns_base",
        "certificate",
        "catch-all",
        "adr-0018",
    ):
        assert phrase in folded, phrase

    adr_0018 = sorted(ADR_DIR.glob("0018-*.md"))[0].read_text(encoding="utf-8")
    assert "ADR-0021" in adr_0018
