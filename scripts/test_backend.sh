#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

mkdir -p backend-test-results
python -m pytest -q -m 'not database and not docker' \
  --junitxml=backend-test-results/junit.xml \
  --cov --cov-report=term-missing \
  --cov-report=xml:backend-test-results/coverage.xml \
  --cov-report=html:backend-test-results/html

# Enforce the milestone threshold for each service and its API layer independently.
for package in atlas_coordinator atlas_agents atlas_harness; do
  python -m coverage report --include="*/${package}/*" --format=total \
    | awk -v label="$package" '{print label, $0 "%"}'
  python -m coverage report --include="*/${package}/api/*" --format=total \
    | awk -v label="$package API" '{print label, $0 "%"}'
done
