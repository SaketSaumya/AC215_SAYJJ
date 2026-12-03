#!/usr/bin/env bash
# Update the existing GitHub OIDC provider's trust condition.
set -euo pipefail

# Match individual signed claims, not the mutable format of the subject string.
# GitHub's immutable subjects embed owner/repository IDs in assertion.sub.
condition="assertion.repository_id == '1390148335' && assertion.ref == 'refs/heads/main' && assertion.environment == 'production' && assertion.job_workflow_ref == 'SaketSaumya/AC215_SAYJJ/.github/workflows/deploy.yml@refs/heads/main'"
gcloud iam workload-identity-pools providers update-oidc github \
  --project atlas-513600 --location global --workload-identity-pool atlas-github \
  --attribute-condition="$condition" --format=none
