#!/usr/bin/env bash
set -Eeuo pipefail

cd "${DEPLOY_DIR:-/opt/streamflow}"

git fetch --prune origin
git checkout "${DEPLOY_BRANCH:-main}"
git reset --hard "origin/${DEPLOY_BRANCH:-main}"

docker compose config --quiet
docker compose pull db
docker compose build --pull bot backend frontend
docker compose up -d db
docker compose up -d --no-build backend bot frontend
docker compose ps
