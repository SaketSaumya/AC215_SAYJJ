#!/usr/bin/env bash
# Restore only the previously approved grants required for the public frontend release.
# The runtime identity already exists and needs no project roles for this nginx proxy.
set -euo pipefail
project=atlas-513600
deployer=atlas-github-deployer@$project.iam.gserviceaccount.com
runtime=atlas-frontend-runtime@$project.iam.gserviceaccount.com
member=serviceAccount:$deployer
gcloud iam service-accounts describe "$runtime" --project "$project" --format=none
role_state=$(mktemp)
trap 'rm -f "$role_state"' EXIT
if gcloud iam roles describe atlasFrontendRelease --project "$project" --format=json > "$role_state" 2>/dev/null; then
  python3 - "$role_state" <<'PY_ROLE'
import json
import sys
from pathlib import Path
actual = json.loads(Path(sys.argv[1]).read_text())
expected = json.loads(Path('infra/kubernetes/application/cloud-run-deployer-role.json').read_text())
if actual.get('deleted') or set(actual['includedPermissions']) != set(expected['includedPermissions']):
    raise SystemExit('Existing release role differs from the reviewed permissions; stop for review.')
PY_ROLE
else
  gcloud iam roles create atlasFrontendRelease --project "$project" \
    --file=infra/kubernetes/application/cloud-run-deployer-role.json --quiet --format=none
fi

gcloud iam service-accounts add-iam-policy-binding "$runtime" --project "$project" \
  --member "$member" --role roles/iam.serviceAccountUser --format=none
gcloud run services add-iam-policy-binding atlas-frontend --project "$project" --region europe-west1 \
  --member "$member" --role projects/$project/roles/atlasFrontendRelease --format=none
gcloud artifacts repositories add-iam-policy-binding atlas-images --project "$project" --location us-east1 \
  --member "$member" --role roles/artifactregistry.reader --format=none
