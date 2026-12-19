#!/usr/bin/env bash
# Expose the loopback-only ATLAS stack to the local Tailscale tailnet.
#
# This script only ever uses Tailscale Serve, which is reachable from the
# tailnet and never from the public internet. It never enables Funnel and never
# publishes a non-loopback Docker port.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

STUDY_HTTPS_PORT=443
CONTROL_UI_HTTPS_PORT=8443
SANDBOX_HTTPS_PORT=9443
STUDY_TARGET="http://127.0.0.1:8000"
CONTROL_UI_TARGET="http://127.0.0.1:18789"
SANDBOX_TARGET="http://127.0.0.1:18790"
LOOPBACK_BASE_URL="http://127.0.0.1:8000"
LOOPBACK_CONTROL_UI_ORIGIN="http://127.0.0.1:18789"
LOOPBACK_SANDBOX_ORIGIN="http://127.0.0.1:18790"
LOOPBACK_PUBLICATIONS=("study:8000" "gateway:18789" "gateway:18790" "router:20128")
ENV_FILE="$ROOT/.env"
COMPOSE=(docker compose)

usage() {
  cat <<'EOF'
Usage: scripts/tailscale-serve.sh <command>

Commands:
  enable   Serve the study app, Control UI, and widget sandbox on the tailnet,
           update .env, recreate gateway and study, and print the remote URLs.
  disable  Remove the three ATLAS Serve routes, restore loopback settings in
           .env, and recreate gateway and study.
  status   Audit Serve/Funnel state, Docker port publications, and the
           effective remote settings. Also probes the tailnet health URLs.

Environment:
  ATLAS_TAILSCALE_HOSTNAME  Override the detected MagicDNS name
                            (<host>.<tailnet>.ts.net) when the Tailscale CLI
                            cannot report it or a name is being staged.

Prerequisites:
  Tailscale is installed, connected, and allowed to run `tailscale serve`.
  HTTPS certificates are enabled for the tailnet (admin console -> DNS).
  The operator can run Docker Compose. Run `make init` first if `.env` and
  secrets do not exist yet.

The script reuses the Compose files of the running stack, so `make dev` keeps
its bind mounts and reload command. It owns the root mounts on HTTPS ports 443,
8443, and 9443. Do not point other Serve routes at those mounts; merge or stop
them first. Use `disable` rather than `tailscale serve reset` so only the ATLAS
routes are removed.
EOF
}

require_tailscale() {
  if ! command -v tailscale >/dev/null 2>&1; then
    echo "tailscale is required; install it and sign in first." >&2
    exit 1
  fi
  if ! tailscale status >/dev/null 2>&1; then
    echo "Tailscale is not connected; run 'tailscale up' first." >&2
    exit 1
  fi
}

require_env_file() {
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "Creating .env and local secrets..."
    ./scripts/init-secrets.sh
  fi
}

detect_compose() {
  # Reuse the exact file set that created the running stack. A `make dev`
  # stack must keep compose.dev.yaml or recreation drops its bind mounts and
  # reload command.
  local container files file
  container="$("${COMPOSE[@]}" ps -aq study 2>/dev/null | head -n 1 || true)"
  if [[ -z "$container" ]]; then
    container="$("${COMPOSE[@]}" ps -aq gateway 2>/dev/null | head -n 1 || true)"
  fi
  [[ -n "$container" ]] || return 0

  files="$(docker inspect "$container" \
    --format '{{ index .Config.Labels "com.docker.compose.project.config_files" }}' \
    2>/dev/null || true)"
  if [[ -z "$files" || "$files" == "<no value>" ]]; then
    return 0
  fi

  COMPOSE=(docker compose)
  IFS=',' read -r -a compose_files <<<"$files"
  for file in "${compose_files[@]}"; do
    COMPOSE+=(-f "$file")
  done
}

tailnet_hostname() {
  local hostname
  if [[ -n "${ATLAS_TAILSCALE_HOSTNAME:-}" ]]; then
    hostname="$ATLAS_TAILSCALE_HOSTNAME"
  else
    # Self is emitted before Peers in `tailscale status --json`, so the first
    # DNSName is this node's MagicDNS name. Avoid a jq dependency.
    hostname="$(
      tailscale status --json 2>/dev/null \
        | grep -o '"DNSName"[[:space:]]*:[[:space:]]*"[^"]*"' \
        | head -n 1 \
        | sed -e 's/.*"\([^"]*\)"$/\1/'
    )"
  fi
  hostname="${hostname%.}"
  if [[ -z "$hostname" ]]; then
    echo "Could not determine the tailnet DNS name." >&2
    echo "Set ATLAS_TAILSCALE_HOSTNAME=<host>.<tailnet>.ts.net and retry." >&2
    exit 1
  fi
  printf '%s\n' "$hostname"
}

write_env() {
  local key="$1"
  local value="$2"
  local escaped
  if grep -q "^${key}=" "$ENV_FILE"; then
    escaped="$(printf '%s' "$value" | sed -e 's/[\\&|]/\\&/g')"
    sed -i "s|^${key}=.*|${key}=${escaped}|" "$ENV_FILE"
  else
    printf '%s=%s\n' "$key" "$value" >>"$ENV_FILE"
  fi
}

write_remote_env() {
  local study_origin="$1"
  local control_ui_origin="$2"
  local sandbox_origin="$3"
  write_env ATLAS_PUBLIC_BASE_URL "$study_origin"
  write_env ATLAS_COOKIE_SECURE "auto"
  write_env ATLAS_TAILSCALE_CONTROL_UI_ORIGIN "$control_ui_origin"
  write_env ATLAS_TAILSCALE_SANDBOX_ORIGIN "$sandbox_origin"
}

recreate_services() {
  "${COMPOSE[@]}" up -d --force-recreate --no-build gateway study
}

require_loopback_ports() {
  local spec service port mapping
  for spec in "${LOOPBACK_PUBLICATIONS[@]}"; do
    service="${spec%%:*}"
    port="${spec##*:}"
    mapping="$("${COMPOSE[@]}" port "$service" "$port" 2>/dev/null || true)"
    [[ -n "$mapping" ]] || continue
    case "$mapping" in
      127.0.0.1:* | "[::1]:"*) ;;
      *)
        echo "Refusing to expose ${service}: its host port maps to '${mapping}'." >&2
        echo "Restore the 127.0.0.1 mapping in compose.yaml first." >&2
        exit 1
        ;;
    esac
  done
}

enable() {
  require_tailscale
  require_env_file
  require_loopback_ports

  local hostname study_origin control_ui_origin sandbox_origin serve_status funnel_status
  hostname="$(tailnet_hostname)"
  study_origin="https://${hostname}"
  control_ui_origin="https://${hostname}:${CONTROL_UI_HTTPS_PORT}"
  sandbox_origin="https://${hostname}:${SANDBOX_HTTPS_PORT}"

  serve_status="$(tailscale serve status 2>/dev/null || true)"
  echo "Current Serve configuration:"
  if [[ -n "$serve_status" ]]; then
    printf '%s\n' "$serve_status"
  else
    echo "No Serve configuration."
  fi
  funnel_status="$(tailscale funnel status 2>/dev/null || true)"
  if grep -q "(Funnel on)" <<<"${serve_status}${funnel_status}"; then
    echo "Funnel is already enabled on this node." >&2
    echo "Disable Funnel first; this deployment is tailnet-only." >&2
    exit 1
  fi

  write_remote_env "$study_origin" "$control_ui_origin" "$sandbox_origin"
  echo "Recreating gateway and study with the tailnet origins..."
  recreate_services
  # Re-check after recreation: a cold stack has no published port to inspect
  # until Compose has started the containers.
  require_loopback_ports

  echo "Serving the study app on HTTPS port ${STUDY_HTTPS_PORT}..."
  tailscale serve --bg --yes --https="$STUDY_HTTPS_PORT" "$STUDY_TARGET"
  echo "Serving the Control UI on HTTPS port ${CONTROL_UI_HTTPS_PORT}..."
  tailscale serve --bg --yes --https="$CONTROL_UI_HTTPS_PORT" "$CONTROL_UI_TARGET"
  echo "Serving the widget sandbox on HTTPS port ${SANDBOX_HTTPS_PORT}..."
  tailscale serve --bg --yes --https="$SANDBOX_HTTPS_PORT" "$SANDBOX_TARGET"

  cat <<EOF

Tailscale Serve is enabled for this tailnet only.

  Study app:      ${study_origin}/
  Control UI:     ${control_ui_origin}/
  Widget sandbox: ${sandbox_origin}/

Verify from another tailnet device:
  1. Log in and confirm the session cookie is Secure in browser devtools.
  2. Open a source, its page viewer, and a citation deep link.
  3. Browse the wiki, generate or take a quiz, and read the feedback.
  4. Open the Control UI, paste OPENCLAW_GATEWAY_TOKEN, and send a chat.
  5. Confirm the pinned mastery widget card renders without an authorization error.
  6. Confirm http://127.0.0.1:8000 still works on this host.

Audit with: scripts/tailscale-serve.sh status
Disable with: scripts/tailscale-serve.sh disable
EOF
}

disable() {
  require_tailscale
  require_env_file

  echo "Removing the ATLAS Serve routes..."
  tailscale serve --yes --https="$STUDY_HTTPS_PORT" "$STUDY_TARGET" off \
    || echo "Study route was not present or could not be removed." >&2
  tailscale serve --yes --https="$CONTROL_UI_HTTPS_PORT" "$CONTROL_UI_TARGET" off \
    || echo "Control UI route was not present or could not be removed." >&2
  tailscale serve --yes --https="$SANDBOX_HTTPS_PORT" "$SANDBOX_TARGET" off \
    || echo "Widget sandbox route was not present or could not be removed." >&2

  local remaining
  if ! remaining="$(tailscale serve status 2>/dev/null)"; then
    echo "FAIL: could not verify the Serve configuration." >&2
    echo "Remote settings were left unchanged; fix Tailscale and retry." >&2
    exit 1
  fi
  if grep -Fq "127.0.0.1:8000" <<<"$remaining" \
    || grep -Fq "127.0.0.1:18789" <<<"$remaining" \
    || grep -Fq "127.0.0.1:18790" <<<"$remaining"; then
    echo "FAIL: an ATLAS Serve route is still configured." >&2
    printf '%s\n' "$remaining" >&2
    echo "Remote settings were left unchanged; fix the route and retry." >&2
    exit 1
  fi

  write_remote_env "$LOOPBACK_BASE_URL" "$LOOPBACK_CONTROL_UI_ORIGIN" "$LOOPBACK_SANDBOX_ORIGIN"
  echo "Restoring loopback-only service settings..."
  recreate_services

  cat <<EOF

Remote access is disabled. The stack is back to its loopback-only defaults.

  Study app:      ${LOOPBACK_BASE_URL}
  Control UI:     ${LOOPBACK_CONTROL_UI_ORIGIN}
  Widget sandbox: ${LOOPBACK_SANDBOX_ORIGIN}

Remaining Serve configuration (if any):
EOF
  printf '%s\n' "$remaining"
}

status() {
  require_tailscale

  local failures=0 serve_status funnel_status hostname spec service port mapping
  serve_status="$(tailscale serve status 2>/dev/null || true)"
  funnel_status="$(tailscale funnel status 2>/dev/null || true)"

  echo "== Tailscale Serve =="
  if [[ -n "$serve_status" ]]; then
    printf '%s\n' "$serve_status"
  else
    echo "No Serve configuration."
  fi

  echo
  echo "== Funnel audit =="
  if grep -q "(Funnel on)" <<<"${serve_status}${funnel_status}"; then
    echo "FAIL: at least one route is public through Funnel." >&2
    echo "Run 'tailscale funnel reset' and re-check." >&2
    failures=1
  else
    echo "OK: no 'Funnel on' route is present."
  fi
  if [[ -n "$funnel_status" ]]; then
    printf '%s\n' "$funnel_status"
  fi

  echo
  echo "== Docker host publications (must be 127.0.0.1) =="
  for spec in "${LOOPBACK_PUBLICATIONS[@]}"; do
    service="${spec%%:*}"
    port="${spec##*:}"
    mapping="$("${COMPOSE[@]}" port "$service" "$port" 2>/dev/null || true)"
    if [[ -z "$mapping" ]]; then
      echo "${service}:${port}: not running"
    else
      echo "${service}:${port}: ${mapping}"
      case "$mapping" in
        127.0.0.1:* | "[::1]:"*) ;;
        *)
          echo "FAIL: ${service} publishes a non-loopback host port." >&2
          failures=1
          ;;
      esac
    fi
  done

  echo
  echo "== Effective remote settings =="
  if [[ -f "$ENV_FILE" ]]; then
    grep -E '^(ATLAS_PUBLIC_BASE_URL|ATLAS_COOKIE_SECURE|ATLAS_TAILSCALE_CONTROL_UI_ORIGIN|ATLAS_TAILSCALE_SANDBOX_ORIGIN)=' \
      "$ENV_FILE" || true
  else
    echo ".env is missing; run make init."
  fi

  echo
  echo "== HTTPS liveness =="
  hostname="$(tailnet_hostname || true)"
  if [[ -n "$hostname" ]] && command -v curl >/dev/null 2>&1; then
    if ! curl --max-time 5 -fsS "https://${hostname}/health"; then
      echo
      echo "Could not reach https://${hostname}/health" >&2
      failures=1
    fi
    if ! curl --max-time 5 -fsS -o /dev/null "https://${hostname}:${SANDBOX_HTTPS_PORT}/mcp-app-sandbox"; then
      echo
      echo "Could not reach https://${hostname}:${SANDBOX_HTTPS_PORT}/mcp-app-sandbox" >&2
      failures=1
    fi
    echo
  else
    echo "Skipped (hostname or curl unavailable)."
  fi

  return "$failures"
}

case "${1:-}" in
  enable)
    detect_compose
    enable
    ;;
  disable)
    detect_compose
    disable
    ;;
  status | audit)
    detect_compose
    status
    ;;
  -h | --help | help | "")
    usage
    ;;
  *)
    echo "Unknown command: $1" >&2
    usage >&2
    exit 1
    ;;
esac
