#!/usr/bin/env bash
set -euo pipefail

# Pass the built frontend image by immutable digest. Reuses the existing GKE backend.
# The coordinator uses Google sign-in, so nginx drops the development X-Dev-User / X-Dev-Role headers (empty values).
IMAGE=${1:?Usage: bash infra/cloud-run/deploy.sh IMAGE@sha256:DIGEST}
[[ "$IMAGE" == *@sha256:* ]] || { echo 'An immutable image digest is required.' >&2; exit 1; }
PROJECT=${PROJECT:-atlas-513600}
REGION=${REGION:-europe-west1}
CONTEXT=${CONTEXT:-gke_atlas-513600_us-east1_atlas-dev-cluster}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)

kubectl --context "$CONTEXT" apply -f "$ROOT/infra/cloud-run/coordinator-internal.yaml"
API_IP=$(kubectl --context "$CONTEXT" -n atlas get service coordinator-internal \
  -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
[[ -n "$API_IP" ]] || { echo 'Wait for coordinator-internal to receive its private IP, then rerun.' >&2; exit 1; }

gcloud run deploy atlas-frontend --project "$PROJECT" --region "$REGION" \
  --image "$IMAGE" --port 3000 --network default --subnet default \
  --vpc-egress private-ranges-only --ingress all --no-invoker-iam-check \
  --set-env-vars "ATLAS_API_URL=http://${API_IP}:9000,ATLAS_DEV_USER_HEADER=,ATLAS_DEV_ROLE_HEADER=" \
  --cpu 1 --memory 512Mi --min-instances 0 --max-instances 3 --timeout 300 --quiet
gcloud run services describe atlas-frontend --project "$PROJECT" --region "$REGION" \
  --format='value(status.url)'
