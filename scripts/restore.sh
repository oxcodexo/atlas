#!/usr/bin/env bash
# Rebuild the local stack from the latest encrypted backup.
#
# The stack is torn down first so PostgreSQL has no active application
# sessions and every service starts from a clean process. The database volume
# is kept: pg_restore replaces its schema and data from the selected backup.
# The CLI itself is shared with the test suite and can run outside Compose with
# ATLAS_RESTORE_LOCAL=1.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'EOF'
Usage: scripts/restore.sh [backup-restore options]

Rebuilds the Compose stack and restores the latest encrypted backup by default.
Pass --backup-id ID to choose one backup, --skip-database or --skip-files for a
partial restore, or --target DIR to restore configuration somewhere other than
./restored-config.

Environment:
  ATLAS_RESTORE_LOCAL=1  run `python -m atlas.cli backup-restore` directly
  ATLAS_RESTORE_CONFIG_TARGET  host directory for restored configuration
EOF
  exit 0
fi

local_mode="${ATLAS_RESTORE_LOCAL:-0}"
host_target="${ATLAS_RESTORE_CONFIG_TARGET:-./restored-config}"
target_set=0
for argument in "$@"; do
  if [[ "$argument" == "--target" || "$argument" == --target=* ]]; then
    target_set=1
  fi
done

restore_args=("$@")
if [[ "$target_set" == "0" ]]; then
  if [[ "$local_mode" == "1" ]]; then
    config_target="$host_target"
  else
    config_target="/app/restored-config"
  fi
  restore_args+=("--target" "$config_target")
fi

if [[ "$local_mode" == "1" ]]; then
  if [[ "$target_set" == "0" ]]; then
    mkdir -p "$host_target"
  fi
  python -m atlas.cli backup-restore "${restore_args[@]}"
  if [[ "$target_set" == "0" ]]; then
    echo "Configuration restored to ${host_target}."
  fi
  exit 0
fi

command -v docker >/dev/null 2>&1 || {
  echo "docker is required (or set ATLAS_RESTORE_LOCAL=1)" >&2
  exit 1
}

mkdir -p "$host_target"
host_target="$(cd "$host_target" && pwd)"

echo "Tearing down the stack before restoring the database..."
docker compose down --remove-orphans

echo "Starting a fresh PostgreSQL container..."
docker compose up -d --wait db

status=0
# The entrypoint runs as root briefly so the bind-mounted restored-config
# directory can be handed to the unprivileged atlas user.
docker compose run --rm --no-deps --user root \
  -v "${host_target}:/app/restored-config" \
  study atlas backup-restore "${restore_args[@]}" || status=$?

echo "Starting the stack from the restored state..."
docker compose up -d

if [[ "$status" == "0" && "$target_set" == "0" ]]; then
  echo "Configuration restored to ${host_target}."
fi
exit "$status"
