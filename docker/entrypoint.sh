#!/bin/sh
set -eu

# Docker Compose mounts secrets as root-owned files outside Swarm. Load them
# before dropping to the unprivileged application user.
load_secret() {
    variable="$1"
    file_variable="${variable}_FILE"
    eval "secret_file=\${$file_variable:-}"
    if [ -n "$secret_file" ]; then
        if [ ! -r "$secret_file" ]; then
            echo "atlas-entrypoint: cannot read $secret_file" >&2
            exit 1
        fi
        secret_value="$(cat "$secret_file")"
        export "$variable=$secret_value"
        unset "$file_variable"
    fi
}

load_secret ATLAS_DB_PASSWORD
load_secret ATLAS_SECRET_KEY
load_secret ATLAS_ADMIN_PASSWORD
load_secret ATLAS_BACKUP_RESTIC_PASSWORD

if [ "$(id -u)" = "0" ]; then
    mkdir -p /home/atlas/.cache /data/sources /data/wiki /app/backups
    chown -R atlas:atlas /home/atlas/.cache /data/sources /data/wiki
    # The backup repository can be large; its contents are already owned by
    # atlas, so only a newly created volume root needs handing over.
    chown atlas:atlas /app/backups
    if [ -d /app/restored-config ]; then
        chown -R atlas:atlas /app/restored-config
    fi
    exec gosu atlas "$@"
fi

exec "$@"
