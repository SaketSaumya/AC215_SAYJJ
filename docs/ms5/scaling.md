# Kubernetes scaling demonstration

Scale **only `atlas-frontend`**. The Harness owns a persistent execution registry and must remain at one replica; this exercise never scales Harness, databases, or the coordinator. It demonstrates replica scaling, not a measured improvement in application capacity or autoscaling.

Prerequisites: restored billing, working gcloud/kubectl, access to the existing cluster, no concurrent deployment or manual replica changes. Use a quiet window. The script refuses an HPA-controlled or unsettled frontend, requires 1–3 initial replicas, and adds only one replica.

```bash
export KUBECONFIG=/tmp/atlas-ms5-kubeconfig
gcloud container clusters get-credentials atlas-dev-cluster --region us-east1 --project atlas-513600
# Stop if the preceding command fails; do not use an implicit context.
python scripts/ci/scaling_demo.py --context gke_atlas-513600_us-east1_atlas-dev-cluster --output reports/scaling-plan
python scripts/ci/scaling_demo.py --context gke_atlas-513600_us-east1_atlas-dev-cluster --output reports/scaling-live --apply
```

The first command is read-only. The apply run records the exact kubectl commands, generation, desired/current/updated/ready/available replica counts and UTC timestamps. It waits for scale-up, then restores and verifies the original count. Each readiness phase has a five-minute deadline. Recovery is attempted even if the scale command times out after taking effect. Resource-version and replica-count preconditions prevent stale writes. Existing output directories are refused.

Evidence: review `scaling.jsonl` and `recovery.json`, then copy the small allowlisted records into `docs/ms5/evidence/scaling-<date>/`. A successful record must show `before`, ready `scaled_up`, ready `restored`, and `success`. Record real outcomes; simulated tests are not scaling evidence.

If recovery fails or the runner is killed, inspect `recovery.json`, the cluster, and concurrent changes. Restore the saved count with `kubectl --context CONTEXT -n atlas scale deployment/atlas-frontend --replicas=ORIGINAL` only after resolving conflicts, then verify all replicas are ready. Logs exclude raw pod specs, environment and credentials.

December 14 UTC result: **PASS**, frontend scaled from 1 ready replica to 2 and restored to 1. [Exact command and readiness log](evidence/scaling-20261214/scaling.jsonl), [saved recovery target](evidence/scaling-20261214/recovery.json). The run lasted 05:22:48–05:23:02 UTC (December 14, 00:22–00:23 ET). Billing had been restored before this run; the December 12 blockage is historical. The script's regression tests cover planning, normal restoration, ambiguous writes, HPA refusal and readiness guards.
