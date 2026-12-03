#!/usr/bin/env bash
# Update the existing MS3 deployments; do not replace their environment, PVCs or Secrets.
set -euo pipefail
build_result=${1:?Usage: bash scripts/ci/deploy_gke.sh CLOUD_BUILD_RESULT.json}
namespace=${GKE_NAMESPACE:-atlas}
repo_dir=$(cd "$(dirname "$0")/../.." && pwd)
deploy_python=${ATLAS_DEPLOY_PYTHON:-$repo_dir/src/coordinator-service/.venv/bin/python}
coordinator_proxy="/api/v1/namespaces/$namespace/services/coordinator:9000/proxy"
frontend_proxy="/api/v1/namespaces/$namespace/services/frontend:3000/proxy"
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

# Read-only internal endpoints: no dev-role headers, pod execution or DB credentials.
# Missing endpoints, malformed replies and unavailable databases all stop before mutation.
# This is a preflight check, not a distributed lock; use a quiet deployment window.
kubectl --request-timeout=20s get --raw "$coordinator_proxy/readyz" > reports/preflight-ready.json
kubectl --request-timeout=20s get --raw "$coordinator_proxy/readyz/campaigns" > reports/preflight-campaigns.json
kubectl --request-timeout=20s get --raw "$coordinator_proxy/readyz/schema" > reports/preflight-schema.json
"$deploy_python" "$repo_dir/scripts/ci/check_release.py" \
  --readiness reports/preflight-ready.json --campaigns reports/preflight-campaigns.json \
  --schema reports/preflight-schema.json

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
  if [ "$deployment" = atlas-frontend ]; then
    # Apply image and readiness together: one rollout, with all other settings preserved.
    python3 - "$repo_dir/infra/kubernetes/application/frontend-patch.json" "$image" <<'PY_PATCH' > reports/frontend-release-patch.json
import json
import sys
from pathlib import Path
patch = json.loads(Path(sys.argv[1]).read_text())
patch['spec']['template']['spec']['containers'][0]['image'] = sys.argv[2]
print(json.dumps(patch))
PY_PATCH
    kubectl -n "$namespace" patch deployment "$deployment" --type=strategic \
      --patch-file reports/frontend-release-patch.json
  else
    kubectl -n "$namespace" set image "deployment/$deployment" "$deployment=$image"
  fi
  kubectl -n "$namespace" rollout status "deployment/$deployment" --timeout=300s
done < reports/deploy-images.tsv

# Read-only HTTP checks through nginx. Do not launch a workload on production.
python3 "$repo_dir/scripts/ci/check_post_rollout.py" --proxy "$frontend_proxy" \
  --timeout "${ATLAS_POST_ROLLOUT_TIMEOUT_SECONDS:-60}" \
  --interval "${ATLAS_POST_ROLLOUT_INTERVAL_SECONDS:-3}"
kubectl -n "$namespace" get deployments atlas-harness atlas-agents atlas-coordinator atlas-frontend \
  -o wide > reports/deployments.txt
printf 'Deployed commit %s to GKE namespace %s.\n' "$GITHUB_SHA" "$namespace"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  printf 'Deployed commit %s to GKE namespace %s.\n' "$GITHUB_SHA" "$namespace" >> "$GITHUB_STEP_SUMMARY"
fi
