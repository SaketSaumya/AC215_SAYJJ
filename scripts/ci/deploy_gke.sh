#!/usr/bin/env bash
# Update the existing MS3 deployments; do not replace their environment, PVCs or Secrets.
set -euo pipefail
build_result=${1:?Usage: bash scripts/ci/deploy_gke.sh CLOUD_BUILD_RESULT.json}
namespace=${GKE_NAMESPACE:-atlas}
mkdir -p reports

# Resolve only the four images produced by this successful build, never a mutable latest tag.
python3 - "$build_result" <<'PY'
import json
import os
import re
import sys
from pathlib import Path

result = json.loads(Path(sys.argv[1]).read_text())
if result.get("status") != "SUCCESS":
    raise SystemExit("Cloud Build did not succeed")
images = result.get("results", {}).get("images", [])
rows = []
for service in ("harness", "agents", "coordinator", "frontend"):
    name = f"atlas-{service}"
    expected = (f"{os.environ['GCP_REGION']}-docker.pkg.dev/{os.environ['GCP_PROJECT']}/"
                f"{os.environ['IMAGE_REPOSITORY']}/{name}:{os.environ['GITHUB_SHA']}")
    matches = [image for image in images if image.get("name") == expected]
    if len(matches) != 1 or not re.fullmatch(r"sha256:[0-9a-f]{64}", matches[0].get("digest", "")):
        raise SystemExit(f"Missing or invalid build digest for {name}")
    rows.append(f"{name}\t{expected.rsplit(':', 1)[0]}@{matches[0]['digest']}")
Path("reports/deploy-images.tsv").write_text("\n".join(rows) + "\n")
PY

# Verify the expected deployment/container names before changing anything.
: > reports/previous-images.tsv
while IFS=$'\t' read -r deployment image; do
  previous=$(kubectl -n "$namespace" get deployment "$deployment" \
    -o "jsonpath={.spec.template.spec.containers[?(@.name=='$deployment')].image}")
  test -n "$previous"
  printf '%s\t%s\n' "$deployment" "$previous" >> reports/previous-images.tsv
done < reports/deploy-images.tsv

# Refuse to restart the single-owner harness during an existing campaign.
# This is a preflight check, not a distributed lock; use a quiet deployment window.
kubectl -n "$namespace" exec deployment/atlas-coordinator -- \
  uv run --no-sync python -c '
import json, urllib.request
req = urllib.request.Request("http://localhost:9000/api/v1/admin/campaigns", headers={"X-Dev-Role": "admin"})
with urllib.request.urlopen(req, timeout=15) as response:
    active = [c for c in json.load(response)["items"] if c["status"] == "ACTIVE"]
if active:
    raise SystemExit("Active campaigns exist; retry deployment after they finish")
'

changed=()
rollback() {
  local status=$?
  trap - EXIT
  if [ "$status" -ne 0 ] && [ "${#changed[@]}" -gt 0 ]; then
    echo 'Deployment failed; restoring previous images.' >&2
    for deployment in "${changed[@]}"; do
      previous=$(awk -F '\t' -v name="$deployment" '$1 == name { print $2 }' reports/previous-images.tsv)
      kubectl -n "$namespace" set image "deployment/$deployment" "$deployment=$previous" || true
    done
    for deployment in "${changed[@]}"; do
      kubectl -n "$namespace" rollout status "deployment/$deployment" --timeout=300s || true
    done
  fi
  exit "$status"
}
trap rollback EXIT

while IFS=$'\t' read -r deployment image; do
  changed+=("$deployment")
  kubectl -n "$namespace" set image "deployment/$deployment" "$deployment=$image"
  kubectl -n "$namespace" rollout status "deployment/$deployment" --timeout=300s
done < reports/deploy-images.tsv

# Read-only HTTP checks through nginx. Do not launch a workload on production.
kubectl -n "$namespace" exec deployment/atlas-frontend -- \
  wget -qO- http://127.0.0.1:3000/healthz
kubectl -n "$namespace" exec deployment/atlas-frontend -- \
  wget -qO- http://127.0.0.1:3000/readyz
kubectl -n "$namespace" get deployments atlas-harness atlas-agents atlas-coordinator atlas-frontend \
  -o wide > reports/deployments.txt
printf 'Deployed commit %s to GKE namespace %s.\n' "$GITHUB_SHA" "$namespace"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  printf 'Deployed commit %s to GKE namespace %s.\n' "$GITHUB_SHA" "$namespace" >> "$GITHUB_STEP_SUMMARY"
fi
