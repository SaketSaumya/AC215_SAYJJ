# ATLAS logging on GKE

ATLAS writes application logs to container stdout/stderr. GKE's managed logging agent collects these streams into Cloud Logging, where they remain queryable independently of the current Pod. This setup reuses that collector; no additional logging agent or application deployment is installed by this change.

Project: `atlas-513600`; cluster: `atlas-dev-cluster`; region: `us-east1`; application namespace: `atlas`. The commands below require access to the project logs, usually through `roles/logging.viewer` or equivalent permissions. Kubernetes log access and Cloud Logging access are separate permissions.

## What is monitored

| Source | Existing signals | How to inspect |
|---|---|---|
| Coordinator | Startup, workflow failures, database sync failures, internal HTTP calls | `--service coordinator`, optionally `--errors` or `--campaign-id` |
| Agents | Startup/backend modes, planning events, model/history failures | `--service agents` |
| Harness | Startup, execution failures, evidence-cache warnings, API requests | `--service harness` |
| Frontend | nginx request/error logs | `--service frontend` |
| Databases | PostgreSQL/MongoDB container logs | `--service postgres` or `--service mongo` |

Cloud logs are diagnostic records, not the authoritative campaign event history. A successful workflow event stored in PostgreSQL is not necessarily emitted as an application log. Use the campaign events API for the complete workflow timeline. The existing plain-text Python loggers often write INFO as well as ERROR to stderr, so transport-level severity alone must not be interpreted as a count of failed campaigns. Inspect the message, logger, campaign state, and exception details together.

The helper's errors query includes Cloud Logging severity plus ERROR/CRITICAL/Traceback markers in text logs. It is a troubleshooting filter, not an error-rate metric. The synthetic check below emits explicit JSON severity to verify that INFO and ERROR are correctly recognized in Cloud Logging.

## Query logs

Run from the repository root in Cloud Shell, or locally with `gcloud` authenticated:

```bash
python3 scripts/cloud_logs.py read --service coordinator --freshness 1h --limit 20
python3 scripts/cloud_logs.py read --service agents --errors --freshness 24h
python3 scripts/cloud_logs.py read --campaign-id YOUR_CAMPAIGN_ID --freshness 24h
```

The helper uses Python's standard library and `gcloud logging read`. It always scopes queries to the configured project, region, cluster, and namespace. Empty query results produce a nonzero exit code instead of claiming that collection was verified. An empty result can mean no matching events, an old time range, a naming mismatch, or collection/configuration issues; it is not by itself proof of a system failure.

Use `--namespace atlas-targets` for target-service logs. The predefined service names describe ATLAS deployments in namespace `atlas`; to inspect dynamic target or k6 Pods, omit `--service` and narrow the filter in Logs Explorer as needed.

For browser queries, open **Logging → Logs Explorer** in project `atlas-513600`. Generate a filter, paste it into the query editor, choose a time range and run it:

```bash
python3 scripts/cloud_logs.py filter --service coordinator
python3 scripts/cloud_logs.py filter --errors
```

Example filter:

```text
resource.type="k8s_container"
resource.labels.project_id="atlas-513600"
resource.labels.location="us-east1"
resource.labels.cluster_name="atlas-dev-cluster"
resource.labels.namespace_name="atlas"
resource.labels.pod_name=~"^atlas-coordinator-"
```

## Verify log collection and severity

First query at least one real service above. A synthetic Job alone does not establish that the actual application logs are being collected.

The verification Job emits three explicitly synthetic JSON records: start (INFO), a handled test exception (ERROR), and completion (INFO). It exits successfully and does not call Gemini, connect to databases, or change existing services. It has no Kubernetes token or application Secret mounts.

```bash
kubectl apply -f infra/kubernetes/logging/smoke-job.yaml
kubectl wait --for=condition=complete job/atlas-logging-smoke -n atlas --timeout=10m
kubectl logs job/atlas-logging-smoke -n atlas
```

Read the `verification_id` from its output. Cloud Logging ingestion may lag behind `kubectl logs`; allow time for collection, then verify the same run there:

```bash
python3 scripts/cloud_logs.py verify --verification-id YOUR_VERIFICATION_ID --freshness 1h
```

Success requires both the INFO start and ERROR handled-error events from that same verification ID, with their severities recognized by Cloud Logging. The local Job's Completed status does not substitute for this check. If verification fails, inspect whether the Job emitted its records, then check log collection, time range, exclusions, project selection and Logging permissions. Do not grant project Owner to fix a log-viewing permission issue.

The Job is eligible for cleanup after one day. To rerun before then, inspect/capture the previous result, delete only `job/atlas-logging-smoke`, and apply its manifest again. Each Pod emits a distinct verification ID. Preserve logs before automatic cleanup; the collection's retention is governed by Cloud Logging settings rather than the Job TTL.

## Save MS3 evidence

```bash
mkdir -p /tmp/atlas-logging-evidence
git rev-parse HEAD > /tmp/atlas-logging-evidence/commit.txt
python3 scripts/cloud_logs.py read --service coordinator --freshness 1h \
  --output /tmp/atlas-logging-evidence/coordinator.json
python3 scripts/cloud_logs.py verify --verification-id YOUR_VERIFICATION_ID \
  --output /tmp/atlas-logging-evidence/verification.json
```

Existing evidence files are not overwritten; use a new filename or directory for another run. With a standalone uploaded bundle, record the originating Git commit separately instead of using `git rev-parse` outside a repository.

Capture a Logs Explorer screenshot of the real service and one showing the synthetic INFO/ERROR events with their verification ID. Keep the query, time range, Job image digest and code version alongside the evidence. Review exported logs before sharing: never publish credentials, request bodies/headers containing secrets, or access tokens. Record the controlled error as synthetic, not as a real production failure or a full campaign test.

## Local checks

```bash
python3 -m unittest discover -s scripts/tests -p 'test_cloud_logs.py'
```

Unit tests validate filter scoping/escaping, same-run evidence matching, severity checks, empty results and evidence-file preservation. Actual Cloud Logging ingestion is verified by running the commands above in the project; local tests do not prove it.

References: [GKE log collection](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/about-logs), [Logging query language](https://docs.cloud.google.com/logging/docs/view/logging-query-language).

## Verified run

The [saved verification records](evidence/logging-20261113/README.md) include the original service samples and synthetic events.

Cloud Shell verification on 2026-11-13 (America/New_York) queried five real entries each for Coordinator, Agents, and Harness in `atlas-dev-cluster` / `atlas`. The samples included campaign-list API requests, readiness checks, and orphan-cleanup calls with HTTP 200 responses. The isolated `atlas-logging-smoke` Job completed and emitted synthetic INFO/ERROR records with verification ID `logging-smoke-atlas-logging-smoke-zstgs`. Querying Cloud Logging for that ID passed the same-run severity check. The service samples and verification records were exported to `~/atlas-logging-evidence/` in Cloud Shell. This verifies log ingestion for the three backend services and synthetic structured severity recognition; the controlled error is not an application failure. Frontend/database log ingestion and a full campaign were not part of this check.

The Harness sample also demonstrated the plain-text severity caveat above: a successful `INFO httpx` Kubernetes API request (`200 OK`) written to stderr appeared with Cloud Logging severity ERROR. That record is not evidence of a failed request. The helper's severity-based troubleshooting query may include such records; it should not be treated as an automatic count of actual failures.
