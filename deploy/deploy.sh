#!/usr/bin/env bash
set -Eeuo pipefail

cd "${DEPLOY_DIR:-/opt/streamflow}"

: "${DEPLOY_SHA:?Supply the tested commit SHA}"
[[ "$DEPLOY_SHA" =~ ^[0-9a-f]{40}$ ]] && [[ "$(git rev-parse HEAD)" == "$DEPLOY_SHA" ]] || {
    echo "Refusing to deploy an unverified checkout" >&2
    exit 1
}
git diff --quiet HEAD --
export APP_REVISION="$DEPLOY_SHA"
echo "Deploying $DEPLOY_SHA (previous checkout: ${PREVIOUS_SHA:-unknown})"

docker compose config --quiet
docker compose pull db
docker compose build --pull migrate frontend
docker compose stop frontend bot backend data-sync
docker compose up --wait --wait-timeout 120 db

# Keep the archive outside the checkout. Do not resume writers after failure.
umask 077
backup_dir="${BACKUP_DIR:-$HOME/streamflow-backups}"
mkdir -p "$backup_dir"
archive="$(mktemp "$backup_dir/$(date -u +%Y%m%dT%H%M%SZ)-$DEPLOY_SHA.XXXXXX")"
docker compose exec -T db sh -ec 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$archive"
docker compose exec -T db pg_restore --list < "$archive" > /dev/null
echo "Pre-migration backup: $archive"

docker compose up --no-deps --force-recreate --exit-code-from migrate migrate
docker compose up --no-deps --no-build --wait --wait-timeout 150 backend
docker compose up --no-deps --no-build --wait --wait-timeout 60 frontend
domain="$(docker compose exec -T frontend printenv APP_DOMAIN)"
[[ "$domain" =~ ^[a-zA-Z0-9.-]+$ ]]
probe() {
    curl --fail --silent --show-error --max-time 10 --retry 5 --retry-all-errors \
        --resolve "$domain:443:127.0.0.1" "https://$domain$1"
}
probe /api/v1/health | grep -E '"database"[[:space:]]*:[[:space:]]*"ok"' > /dev/null
probe /games | grep -F 'id="root"' > /dev/null
docker compose up --no-deps --no-build --wait --wait-timeout 150 bot
docker compose up --no-deps --no-build --wait --wait-timeout 30 data-sync
docker compose ps
