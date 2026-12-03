# Public website availability

The public page can stop responding even when nobody is using ATLAS. Cloud Monitoring uptime checks watch the existing public HTTPS entry and email the configured recipient when failures persist. No additional application container, SMTP account or mail API key is needed.

## What gets checked

| Check | Expected response | Purpose |
|---|---|---|
| Homepage `/` | HTTP 200 with `<title>ATLAS</title>` | Detect unavailable gateway or incorrect HTML |
| API `/readyz` | HTTP 200 with JSON `status` equal to `ready` | Detect failure on the public proxy-to-Coordinator path |

Both checks run every five minutes from the USA checker locations with a ten-second timeout and TLS certificate validation. Each check has its own alert policy: at least two checker locations must report failure for five minutes. Email is requested on incident opening and recovery. Probe intervals, metric ingestion and notification processing mean this is not an exact five-minute delivery guarantee.

The checks and email policies were installed in `atlas-513600` on December 3, 2026. Cloud Shell returned the following resource IDs; the Monitoring console also showed the homepage check passing in North America:

| Check | Uptime check ID | Alert policy ID |
|---|---|---|
| Homepage | `atlas-public-homepage-wWFAKXUOfc4` | `12635287574504033444` |
| API readiness | `atlas-public-api-ready-CwmlChDy2VE` | `9406949299642318386` |

The email-delivery procedure below verifies notification routing separately from resource creation. Existing release/runtime log-alert policies are managed separately; this setup changes only its own labeled resources.

These are HTTP checks. They do not execute frontend JavaScript or sign in. `/readyz` reports Coordinator configuration, rather than actively probing MongoDB, PostgreSQL, Gemini or k6. The browser walkthrough and application tests exercise those additional interactions separately.

## Install from Cloud Shell

Use the repository's `yuanke/frontend-uptime-monitoring` branch, or the branch into which this work has been merged. Python 3 and an authenticated `gcloud` are sufficient; there are no pip dependencies.

First inspect the configuration and check the actual responses. Neither command changes cloud resources:

```bash
python3 scripts/cloud_uptime.py plan
python3 scripts/cloud_uptime.py preflight
```

Enable the Monitoring API if the project administrator has not already done so:

```bash
gcloud services enable monitoring.googleapis.com --project=atlas-513600
```

The installing user needs permissions to list/create/update uptime checks, alert policies and notification channels, for example `roles/monitoring.editor`. This is a setup permission; application service accounts do not need it. Enabling the API separately requires Service Usage permissions.

Set the recipient at runtime, rather than placing a personal address in Git:

```bash
read -r -p 'Alert recipient email: ' ATLAS_UPTIME_EMAIL
python3 scripts/cloud_uptime.py apply --email "$ATLAS_UPTIME_EMAIL"
unset ATLAS_UPTIME_EMAIL
python3 scripts/cloud_uptime.py status
```

The default project is `atlas-513600`; the default URL is the existing public `atlas-frontend` Cloud Run origin. `--project` and `--url` override them. `apply` first checks both responses, then creates one email channel, two uptime checks and two policies. Repeat execution reuses resources by display name and ownership label. It refuses to change an unrelated resource with the same name. A partial installation can be completed by repeating the command. An API error can leave resources already created in place; inspect `status` before retrying.

To add recipients in the console, create one email notification channel for each address and select the channels in both policies. This script configures one channel: repeating `apply` replaces each policy's channel selection with that channel, so preserve manual multi-recipient settings by using the console for subsequent updates.

## Verify collection and notification

1. Open **Monitoring → Uptime checks** in project `atlas-513600`. Wait for probe results for `ATLAS public homepage` and `ATLAS public api-ready`; confirm they pass from multiple locations.
2. Open **Monitoring → Alerting → Edit notification channels** and confirm the email destination. Complete verification if the console requests it. Check spam/quarantine rules for the school mailbox.
3. To test delivery without breaking ATLAS, create a temporary duplicate uptime check in the console. Give it a clearly marked test name and require a body string such as `ATLAS-UPTIME-DELIBERATE-MISMATCH` that the page does not contain. Attach a temporary alert policy and the same email channel using the two-location/five-minute rule.
4. Wait for the test incident and email. Change the temporary check to the correct matcher, then confirm recovery and its notification. Delete the temporary check and policy afterwards. Keep the production checks unchanged.
5. Record check/policy names, the test incident time and delivery outcome. Redact recipient addresses from shared screenshots. Installing a configuration alone is not proof of email delivery.

## Investigate an alert

Start with the failed check's response status and latency. If both checks fail, inspect Cloud Run status and request logs. If only `/readyz` fails, inspect the gateway's upstream connection, Coordinator readiness and GKE workload status. Use `scripts/cloud_logs.py` to narrow service logs by time or campaign. For HTTP 200 with a blank browser page, open the browser console and inspect JavaScript/network errors; the HTTP checks cannot detect every rendering failure.

To stop notifications temporarily, disable the two policies in Monitoring. To stop probe traffic too, disable or delete the uptime checks. Delete the `ATLAS uptime email` channel only after removing its policy references. Resources installed by this script carry `managed_by=atlas-uptime`.

## Costs

The [Cloud Observability pricing page](https://cloud.google.com/products/observability/pricing) currently lists one million free uptime-check executions per project per month and $0.30 per 1,000 executions beyond the allowance. Checkers count separately: two checks at five-minute intervals with three checker locations would produce about 51,840 executions in a 30-day month. Confirm the actual checker count in Monitoring and account for other checks in the project.

Email uses Cloud Monitoring notification channels, not a separately purchased mail service. Requests still reach Cloud Run and can generate request, compute, network and logging usage. The pricing page lists metric-alert pricing with a future effective date of September 1, 2027; review the current rates before leaving checks running long term.

## Local checks

```bash
python3 -m unittest discover -s scripts/tests -p 'test_cloud_uptime.py' -v
```

Tests cover response-content failures, configuration scope, retrying installation without duplicates, refusing unmanaged resources and offline plan generation. Live probe results and email delivery are verified in Cloud Monitoring after installation.

For JSONPath exact matching, the Monitoring API expects `content` to contain a JSON-encoded literal. The readiness check therefore uses `json.dumps("ready")`, producing `"\"ready\""` in the outgoing JSON. A bare `ready` causes an HTTP 400 during check creation, even when the endpoint itself returns a healthy response. The regression test validates the encoded value before comparison.

An existing uptime check's monitored resource cannot be updated. Repeat installation sends only mutable fields in the PATCH body and update mask. If the host or project differs from the existing check, the script stops; use a separately named check for a different target. Regression tests cover both repeated installation and changed-target rejection.
