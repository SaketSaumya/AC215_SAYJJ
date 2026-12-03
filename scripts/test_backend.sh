#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# CI uses the same suite with disposable databases and publishes into reports/.
python_bin=${ATLAS_TEST_PYTHON:-python}
report_dir=${ATLAS_TEST_REPORT_DIR:-backend-test-results}
markers=${ATLAS_TEST_MARKERS:-not database and not docker}
mkdir -p "$report_dir"
"$python_bin" -m pytest -q -m "$markers" \
  --junitxml="$report_dir/junit.xml" \
  --cov --cov-report=term-missing \
  --cov-report="xml:$report_dir/coverage.xml" \
  --cov-report="html:$report_dir/html" \
  --cov-report="json:$report_dir/coverage.json"

# Enforce the milestone threshold for each service and its API layer independently.
for package in atlas_coordinator atlas_agents atlas_harness; do
  "$python_bin" -m coverage report --fail-under=50 --include="*/${package}/*" --format=total \
    | awk -v label="$package" '{print label, $0 "%"}'
  "$python_bin" -m coverage report --fail-under=50 --include="*/${package}/api/*" --format=total \
    | awk -v label="$package API" '{print label, $0 "%"}'
done
