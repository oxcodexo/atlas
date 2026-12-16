#!/bin/sh
# Build each agent's writable workspace and one workspace-scoped MCP bundle.
#
# A per-agent tool deny for another agent's prefix is inherited by a spawned
# tutor and removes that tutor's own MCP tools. Workspace bundles avoid that
# inheritance: each workspace declares only the token for its own scope, and the
# study service enforces each token's write scope.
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
TUTOR_READ_TOOLS='"wiki_index", "wiki_search", "wiki_get", "source_search", "source_get_page", "wiki_lint", "user_profile", "quiz_get", "quiz_attempts", "quiz_progress_get", "progress_get", "mastery_get"'
TUTOR_WRITE_TOOLS='"wiki_apply", "wiki_propose", "review_submit", "review_status", "quiz_generate", "quiz_grade", "quiz_progress_save", "sandbox_run"'
ATLAS_WRITE_TOOLS='"wiki_apply", "review_submit", "review_status", "review_decide", "quiz_progress_save"'

for scope in atlas ada euler turing codd shannon berners; do
  upper=$(printf '%s' "$scope" | tr '[:lower:]' '[:upper:]')
  token=$(printenv "ATLAS_${upper}_MCP_TOKEN" || true)
  if [ -z "$token" ]; then
    echo "gateway-entrypoint: ATLAS_${upper}_MCP_TOKEN is not set" >&2
    exit 1
  fi

  if [ "$scope" = "atlas" ]; then
    tools="$READ_TOOLS, $ATLAS_WRITE_TOOLS"
  else
    tools="$TUTOR_READ_TOOLS, $TUTOR_WRITE_TOOLS"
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

exec node /app/dist/index.js gateway \
  --bind "${OPENCLAW_GATEWAY_BIND:-lan}" \
  --port "${OPENCLAW_GATEWAY_PORT:-18789}"
