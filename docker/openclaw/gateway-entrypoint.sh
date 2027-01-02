#!/bin/sh
# Build each agent's writable workspace and one workspace-scoped MCP bundle.
#
# A per-agent tool deny for another agent's prefix is inherited by a spawned
# tutor and removes that tutor's own MCP tools. Workspace bundles avoid that
# inheritance: each workspace declares only its own scoped endpoint, path, and
# tool filter. The single internal token (ATLAS_MCP_TOKEN) covers every path
# scope, and the study service keeps using the path scope as the effective
# write and assessment scope. Legacy per-scope ATLAS_<SCOPE>_MCP_TOKEN values
# remain accepted as a fallback.
#
# OpenClaw merges every enabled workspace bundle into every agent, so wiki and
# source reads across courses work and every agent still sees the other
# prefixes. The `atlas-scope-guard` plugin's before_tool_call hook blocks a
# write or an assessment read whose prefix does not match the calling agent;
# that is the runtime scope-isolation layer.
#
# The versioned workspaces are mounted read-only under /opt/atlas/workspaces.
# Copy them into the state volume so the generated `.mcp.json` (which contains a
# bearer token) never touches the repository working tree.
set -eu
umask 077

READ_TOOLS='"wiki_index", "wiki_search", "wiki_get", "source_search", "source_get_page", "wiki_lint", "user_profile", "quiz_get", "quiz_attempts", "quiz_progress_get", "progress_get", "mastery_get"'
TUTOR_WRITE_TOOLS='"wiki_apply", "wiki_propose", "review_submit", "review_status", "quiz_generate", "quiz_grade", "sandbox_run"'
ATLAS_WRITE_TOOLS='"wiki_apply", "review_submit", "review_status", "review_decide", "quiz_progress_save"'

owner_token=$(printenv ATLAS_MCP_TOKEN || true)

for scope in atlas ada euler turing codd shannon berners; do
  upper=$(printf '%s' "$scope" | tr '[:lower:]' '[:upper:]')
  token="$owner_token"
  if [ -z "$token" ]; then
    token=$(printenv "ATLAS_${upper}_MCP_TOKEN" || true)
  fi
  if [ -z "$token" ]; then
    echo "gateway-entrypoint: ATLAS_MCP_TOKEN (or legacy ATLAS_${upper}_MCP_TOKEN) is not set" >&2
    exit 1
  fi

  if [ "$scope" = "atlas" ]; then
    tools="$READ_TOOLS, $ATLAS_WRITE_TOOLS"
  else
    tools="$READ_TOOLS, $TUTOR_WRITE_TOOLS"
  fi

  workspace="/home/node/.openclaw/workspace-$scope"
  # Docker creates missing bind-mount points inside a named volume as root.
  # Older deployments mounted the prompts directly, leaving root-owned empty
  # directories behind. The parent is writable by node, so drop such an empty
  # mount point and recreate it with the correct owner before copying.
  if [ -d "$workspace" ] && [ ! -w "$workspace" ]; then
    rmdir "$workspace" 2>/dev/null || {
      echo "gateway-entrypoint: $workspace is not writable by uid $(id -u)" >&2
      exit 1
    }
  fi
  mkdir -p "$workspace"
  cp -a "/opt/atlas/workspaces/$scope/." "$workspace/"

  # Drop the unscoped directory used by the first bundle iteration so a
  # persisted gateway volume cannot keep duplicate plugin ids around.
  rm -rf "$workspace/.openclaw/extensions/atlas-mcp"

  plugin_dir="$workspace/.openclaw/extensions/atlas-mcp-$scope"
  mkdir -p "$plugin_dir"
  cat >"$plugin_dir/.mcp.json" <<EOF
{
  "mcpServers": {
    "atlas-$scope": {
      "url": "http://study:8000/mcp/$scope",
      "transport": "streamable-http",
      "enabled": true,
      "headers": {
        "Authorization": "Bearer $token"
      },
      "connectionTimeoutMs": 30000,
      "requestTimeoutMs": 15000,
      "toolFilter": {
        "include": [$tools]
      }
    }
  }
}
EOF
  chmod 600 "$plugin_dir/.mcp.json"
done

# Match Study's origin validation: trim surrounding whitespace, lowercase the
# scheme and host, and drop a single trailing slash. Any other path, query,
# fragment, or credentials are rejected at startup instead of silently
# configuring an origin the browser will never send.
normalize_origin() {
  value=$(printf '%s' "$1" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
  name=$2
  case "$value" in
    ""|*[[:space:]]*|*[[:cntrl:]]*)
      echo "gateway-entrypoint: $name must be a single http(s) origin" >&2
      return 1
      ;;
    *://*) ;;
    *)
      echo "gateway-entrypoint: $name must include an http(s) scheme" >&2
      return 1
      ;;
  esac
  scheme=$(printf '%s' "${value%%://*}" | tr '[:upper:]' '[:lower:]')
  case "$scheme" in
    http|https) ;;
    *)
      echo "gateway-entrypoint: $name must use http or https" >&2
      return 1
      ;;
  esac
  netloc=${value#*://}
  case "$netloc" in
    *\?*|*\#*|*@*|:*|*:|"")
      echo "gateway-entrypoint: $name must be an origin without credentials, query, or fragment" >&2
      return 1
      ;;
  esac
  case "$netloc" in
    */) netloc=${netloc%/} ;;
  esac
  case "$netloc" in
    ""|*/*)
      echo "gateway-entrypoint: $name must be an origin without a path" >&2
      return 1
      ;;
  esac
  netloc=$(printf '%s' "$netloc" | tr '[:upper:]' '[:lower:]')
  printf '%s://%s' "$scheme" "$netloc"
}

# Derive generic public origins from the DuckDNS base unless the operator set
# exact overrides. Compose already interpolates these for the gateway container
# when the base is set; the entrypoint still resolves blanks for local fallback
# and must not trust an empty environment value as an origin.
base=$(printenv ATLAS_DUCKDNS_BASE || true)
base=$(printf '%s' "$base" | tr '[:upper:]' '[:lower:]')
if [ -n "$base" ] && [ "$base" != "localhost" ]; then
  derived_control_ui_origin="https://ctrl.$base"
  derived_sandbox_origin="https://sandbox.$base"
else
  derived_control_ui_origin="http://127.0.0.1:18789"
  derived_sandbox_origin="http://127.0.0.1:18790"
fi
control_ui_origin=$(printenv ATLAS_CONTROL_UI_ORIGIN || true)
sandbox_origin=$(printenv ATLAS_SANDBOX_ORIGIN || true)
# Compose interpolates https://ctrl.localhost and https://sandbox.localhost when
# ATLAS_DUCKDNS_BASE=localhost. Treat those derived URLs as unset so the runtime
# keeps the documented loopback defaults; other explicit overrides still win.
if [ "$base" = "localhost" ]; then
  control_ui_origin_lower=$(printf '%s' "$control_ui_origin" | tr '[:upper:]' '[:lower:]')
  if [ "$control_ui_origin_lower" = "https://ctrl.localhost" ]; then
    control_ui_origin=""
  fi
  sandbox_origin_lower=$(printf '%s' "$sandbox_origin" | tr '[:upper:]' '[:lower:]')
  if [ "$sandbox_origin_lower" = "https://sandbox.localhost" ]; then
    sandbox_origin=""
  fi
fi
if [ -z "$control_ui_origin" ]; then
  control_ui_origin="$derived_control_ui_origin"
else
  control_ui_origin=$(normalize_origin "$control_ui_origin" ATLAS_CONTROL_UI_ORIGIN)
fi
if [ -z "$sandbox_origin" ]; then
  sandbox_origin="$derived_sandbox_origin"
else
  sandbox_origin=$(normalize_origin "$sandbox_origin" ATLAS_SANDBOX_ORIGIN)
fi
export ATLAS_CONTROL_UI_ORIGIN="$control_ui_origin"
export ATLAS_SANDBOX_ORIGIN="$sandbox_origin"

exec node /app/dist/index.js gateway \
  --bind "${OPENCLAW_GATEWAY_BIND:-lan}" \
  --port "${OPENCLAW_GATEWAY_PORT:-18789}"
