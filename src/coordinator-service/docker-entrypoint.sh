#!/bin/bash
# Usage: docker-entrypoint.sh [serve|test|shell|<command>]
set -e

case "${1:-serve}" in
  serve)
    # public API + background workflow runner (ATLAS_WORKFLOW_ENABLED=false to run the API only)
    exec uv run --no-sync uvicorn atlas_coordinator.api.app:create_app --factory \
      --host 0.0.0.0 --port "${ATLAS_PORT:-9000}"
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
