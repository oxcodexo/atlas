#!/usr/bin/env bash
# Rebuild the local stack from the latest encrypted backup.
#
# The study and worker services are stopped first so PostgreSQL has no active
# application sessions while pg_restore replaces the schema. The CLI itself is
# shared with the test suite and can run outside Compose with
# ATLAS_RESTORE_LOCAL=1.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'EOF'
Usage: scripts/restore.sh [backup-restore options]

Restores the latest encrypted backup by default. Pass --backup-id ID to choose
one backup, --skip-database or --skip-files for a partial restore, or --target
DIR to restore configuration somewhere other than ./restored-config.

Environment:
  ATLAS_RESTORE_LOCAL=1  run `python -m atlas.cli backup-restore` directly
  ATLAS_RESTORE_CONFIG_TARGET  host directory for restored configuration
EOF
  exit 0
fi

local_mode="${ATLAS_RESTORE_LOCAL:-0}"
target_set=0
for argument in "$@"; do
  if [[ "$argument" == "--target" || "$argument" == --target=* ]]; then
    target_set=1
  fi
done

restore_args=("$@")
if [[ "$target_set" == "0" ]]; then
  if [[ "$local_mode" == "1" ]]; then
    config_target="${ATLAS_RESTORE_CONFIG_TARGET:-./restored-config}"
  else
    config_target="/app/restored-config"
  fi
  restore_args+=("--target" "$config_target")
else
  config_target="${ATLAS_RESTORE_CONFIG_TARGET:-./restored-config}"
fi

if [[ "$local_mode" == "1" ]]; then
  if [[ "$target_set" == "0" ]]; then
    mkdir -p "${ATLAS_RESTORE_CONFIG_TARGET:-./restored-config}"
  fi
  python -m atlas.cli backup-restore "${restore_args[@]}"
  echo "Configuration restored to ${config_target}."
  exit 0
fi

command -v docker >/dev/null 2>&1 || {
  echo "docker is required (or set ATLAS_RESTORE_LOCAL=1)" >&2
  exit 1
}

mkdir -p restored-config

echo "Stopping study and worker before restoring the database..."
docker compose stop study worker

status=0
# The entrypoint runs as root briefly so the bind-mounted restored-config
# directory can be handed to the unprivileged atlas user.
docker compose run --rm --no-deps --user root study \
  atlas backup-restore "${restore_args[@]}" || status=$?

echo "Restarting study and worker..."
docker compose up -d study worker

if [[ "$status" == "0" ]]; then
  echo "Configuration restored to ${config_target}."
fi
exit "$status"
