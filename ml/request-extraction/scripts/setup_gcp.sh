#!/usr/bin/env bash
# One-time setup of a Google Cloud project for the request-extraction experiment.
# Safe to re-run: existing resources are kept. Run it again with PROJECT=... to move to another project,
# then update configs/gcp.yaml to match.
#
#   bash scripts/setup_gcp.sh
set -euo pipefail

PROJECT="${PROJECT:-project-4ac7148a-da89-4827-87d}"
REGION="${REGION:-us-central1}"
BUCKET="${BUCKET:-${PROJECT}-ml}"
REPOSITORY="${REPOSITORY:-atlas-ml}"
TRAINER="${TRAINER:-atlas-trainer}"
SECRET="${SECRET:-wandb-api-key}"
SECRETS_FILE="${SECRETS_FILE:-$(cd "$(dirname "$0")/../../../.." && pwd)/secrets/atlas.env}"

NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
BUILDER="${NUMBER}-compute@developer.gserviceaccount.com"
TRAINER_SA="${TRAINER}@${PROJECT}.iam.gserviceaccount.com"

echo "== APIs"
gcloud services enable aiplatform.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com \
  secretmanager.googleapis.com storage.googleapis.com iam.googleapis.com --project "$PROJECT"

echo "== bucket and image registry"
gcloud storage buckets describe "gs://$BUCKET" --project "$PROJECT" >/dev/null 2>&1 \
  || gcloud storage buckets create "gs://$BUCKET" --project "$PROJECT" --location "$REGION" --uniform-bucket-level-access
gcloud artifacts repositories describe "$REPOSITORY" --location "$REGION" --project "$PROJECT" >/dev/null 2>&1 \
  || gcloud artifacts repositories create "$REPOSITORY" --repository-format=docker --location "$REGION" --project "$PROJECT"

echo "== Cloud Build may build and push images (it runs as the default compute service account)"
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$BUILDER" \
  --role roles/cloudbuild.builds.builder --condition=None >/dev/null

echo "== service account the training job runs as"
gcloud iam service-accounts describe "$TRAINER_SA" --project "$PROJECT" >/dev/null 2>&1 \
  || gcloud iam service-accounts create "$TRAINER" --project "$PROJECT" --display-name "ATLAS training jobs"
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$TRAINER_SA" \
  --role roles/storage.objectAdmin >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$TRAINER_SA" \
  --role roles/logging.logWriter --condition=None >/dev/null
# Pipeline runs start their steps as this account, which needs Vertex AI access to do so.
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$TRAINER_SA" \
  --role roles/aiplatform.user --condition=None >/dev/null

echo "== W&B key in Secret Manager (read from $SECRETS_FILE, never printed)"
KEY="$(grep -E '^WANDB_API_KEY=' "$SECRETS_FILE" | head -1 | cut -d= -f2-)"
[ -n "$KEY" ] || { echo "WANDB_API_KEY missing from $SECRETS_FILE" >&2; exit 1; }
if gcloud secrets describe "$SECRET" --project "$PROJECT" >/dev/null 2>&1; then
  printf '%s' "$KEY" | gcloud secrets versions add "$SECRET" --project "$PROJECT" --data-file=- >/dev/null
else
  printf '%s' "$KEY" | gcloud secrets create "$SECRET" --project "$PROJECT" --replication-policy=automatic --data-file=- >/dev/null
fi
unset KEY
gcloud secrets add-iam-policy-binding "$SECRET" --project "$PROJECT" --member "serviceAccount:$TRAINER_SA" \
  --role roles/secretmanager.secretAccessor >/dev/null

echo "done: project $PROJECT, bucket gs://$BUCKET, registry $REPOSITORY, job account $TRAINER_SA"
