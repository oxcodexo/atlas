#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

umask 077

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi
chmod 600 .env

# Add variables introduced in .env.example since this .env was created without
# overwriting existing values (model choices, secrets, origins, etc.).
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] || continue
  key="${line%%=*}"
  if ! grep -q "^${key}=" .env; then
    if [[ -s .env && -n "$(tail -c 1 .env)" ]]; then
      printf '\n' >> .env
    fi
    printf '%s\n' "$line" >> .env
    echo "Added missing ${key} from .env.example"
  fi
done < .env.example

mkdir -p secrets
chmod 700 secrets

read_env() {
  local key="$1"
  sed -n "s/^${key}=//p" .env | head -n 1
}

write_env() {
  local key="$1"
  local value="$2"
  if grep -q "^${key}=" .env; then
    sed -i "s|^${key}=.*|${key}=${value}|" .env
  else
    printf '%s=%s\n' "$key" "$value" >> .env
  fi
}

ensure_env_secret() {
  local key="$1"
  local current
  current="$(read_env "$key")"
  if [[ -z "$current" || "$current" == "change-me" ]]; then
    write_env "$key" "$(openssl rand -hex 32)"
  fi
}

ensure_secret_file() {
  local path="$1"
  local bytes="$2"
  if [[ ! -s "$path" ]]; then
    printf '%s' "$(openssl rand -hex "$bytes")" > "$path"
  fi
  chmod 600 "$path"
}

ensure_env_secret OPENCLAW_GATEWAY_TOKEN
ensure_env_secret ROUTER_INITIAL_PASSWORD
ensure_env_secret ROUTER_JWT_SECRET

ensure_secret_file secrets/db_password.txt 24
ensure_secret_file secrets/secret_key.txt 32
ensure_secret_file secrets/admin_password.txt 24
ensure_secret_file secrets/restic_password.txt 32

chmod 600 .env secrets/*

cat <<'EOF'
Local secrets are ready.

  .env                       mode 600
  secrets/                   mode 700
  secrets/db_password.txt    mode 600
  secrets/secret_key.txt     mode 600
  secrets/admin_password.txt mode 600
  secrets/restic_password.txt mode 600

The initial local account is `student`; its password is in
secrets/admin_password.txt. Change it after first login with:

  docker compose run --rm study atlas user-set-password

Never commit .env or secrets/. They are git-ignored.
EOF
