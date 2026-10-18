#!/bin/bash
# Usage: docker-entrypoint.sh [serve|test|shell|<command>]
set -e

case "${1:-serve}" in
  serve)
    mkdir -p "${ATLAS_RUNTIME_DIR:-/app/runtime-artifacts}"
    # k6 runs with --pull never: fetch it (and the sample target) in the background so the first campaign is fast.
    for image in "${ATLAS_K6_IMAGE:-grafana/k6:1.0.0}" ${ATLAS_PREPULL_IMAGES:-}; do
      (docker image inspect "$image" >/dev/null 2>&1 || docker pull -q "$image" >/dev/null 2>&1 \
        && echo "image ready: $image" || echo "WARNING: could not pull $image") &
    done
    exec uv run --no-sync uvicorn atlas_harness.api.app:create_app --factory --host 0.0.0.0 --port "${ATLAS_PORT:-9200}"
    ;;
  test)
    exec uv run pytest
    ;;
  shell)
    exec /bin/bash
    ;;
  *)
    exec "$@"
    ;;
esac
