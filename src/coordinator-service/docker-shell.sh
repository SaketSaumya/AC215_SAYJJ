#!/bin/bash
# Build and run the coordinator-service container (course-style helper). Run from src/coordinator-service.
#   sh docker-shell.sh          -> starts the API on http://localhost:9000 (agents and harness stubbed)
#   sh docker-shell.sh shell    -> opens a shell in the container
set -e

export IMAGE_NAME="atlas-coordinator"
export REPO_ROOT=$(cd ../.. && pwd)

docker build -t $IMAGE_NAME -f Dockerfile "$REPO_ROOT"

docker run --rm --name $IMAGE_NAME -ti \
  -p 9000:9000 \
  --env-file "$( [ -f .env ] && echo .env || echo .env.example )" \
  $IMAGE_NAME "${1:-serve}"
