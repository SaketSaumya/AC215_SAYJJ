#!/bin/bash
# Usage: docker-entrypoint.sh [serve|test|shell|<command>]
set -e

case "${1:-serve}" in
  serve)
    exec uv run --no-sync uvicorn atlas_agents.api.app:create_app --factory --host 0.0.0.0 --port "${ATLAS_PORT:-9100}"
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
