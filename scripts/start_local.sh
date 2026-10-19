#!/usr/bin/env bash
# Build and start ATLAS from any working directory. Pass service names to start a subset.
set -euo pipefail
repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_dir"
compose_args=(-f infra/compose/docker-compose.yml)
if [[ -f infra/compose/.env ]]; then
  compose_args+=(--env-file infra/compose/.env)
fi
docker compose "${compose_args[@]}" config --quiet
# Targets also use this shared network; application shutdown must leave it intact.
if ! docker network inspect atlas-local >/dev/null 2>&1; then
  docker network create --label atlas.managed=true atlas-local >/dev/null 2>&1 \
    || docker network inspect atlas-local >/dev/null
fi
mkdir -p runtime-artifacts
docker compose "${compose_args[@]}" up --build -d --wait --wait-timeout 300 "$@"
