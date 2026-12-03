#!/usr/bin/env bash
# Prepared setup plan. Run only after the exact IAM grants have been approved.
# Does not enable billing, create environments, or enable production deployment.
set -euo pipefail
project=atlas-513600
deployer=atlas-github-deployer@atlas-513600.iam.gserviceaccount.com
builder=atlas-ci-builder@atlas-513600.iam.gserviceaccount.com

gcloud iam service-accounts add-iam-policy-binding "$deployer" --project "$project" \
  --role roles/iam.workloadIdentityUser \
  --member 'principalSet://iam.googleapis.com/projects/137413154615/locations/global/workloadIdentityPools/atlas-github/attribute.repository_id/1390148335' --format=none
gcloud iam service-accounts add-iam-policy-binding "$builder" --project "$project" \
  --role roles/iam.serviceAccountUser --member "serviceAccount:$deployer" --format=none
for role in roles/cloudbuild.builds.editor roles/container.clusterViewer roles/serviceusage.serviceUsageConsumer; do
  gcloud projects add-iam-policy-binding "$project" --role "$role" \
    --member "serviceAccount:$deployer" --condition=None --format=none
done
gcloud projects add-iam-policy-binding "$project" --role roles/logging.logWriter \
  --member "serviceAccount:$builder" --condition=None --format=none
gcloud storage buckets add-iam-policy-binding gs://atlas-513600_cloudbuild \
  --role roles/storage.objectCreator --member "serviceAccount:$deployer" --format=none
gcloud storage buckets add-iam-policy-binding gs://atlas-513600_cloudbuild \
  --role roles/storage.objectViewer --member "serviceAccount:$builder" --format=none
# gcloud builds submit reads bucket metadata before uploading source. Keep that
# read permission on this bucket only; no bucket creation/update permissions.
if ! gcloud iam roles describe atlasBuildBucketMetadata --project "$project" --format=none >/dev/null 2>&1; then
  gcloud iam roles create atlasBuildBucketMetadata --project "$project" \
    --title='ATLAS build source bucket metadata' \
    --description='Read metadata of the existing CI source bucket for gcloud builds submit; bind only on that bucket.' \
    --permissions=storage.buckets.get --stage=GA
fi
# A newly created custom role can take time to become visible to bucket IAM.
for attempt in 1 2 3 4 5; do
  if gcloud storage buckets add-iam-policy-binding gs://atlas-513600_cloudbuild \
    --role "projects/$project/roles/atlasBuildBucketMetadata" \
    --member "serviceAccount:$deployer" --format=none; then
    break
  fi
  if [ "$attempt" = 5 ]; then exit 1; fi
  sleep 5
done
gcloud artifacts repositories add-iam-policy-binding atlas-images --project "$project" --location us-east1 \
  --role roles/artifactregistry.writer --member "serviceAccount:$builder" --format=none
