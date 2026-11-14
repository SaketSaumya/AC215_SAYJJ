# Cloud Logging verification — November 13, 2026

These are the original Cloud Shell JSON exports from project `atlas-513600`, cluster `atlas-dev-cluster`, namespace `atlas`. Timestamps use UTC; the check ran on November 13 in America/New_York.

- `coordinator.json`: five API and readiness log entries with HTTP 200 responses.
- `agents.json`: five readiness log entries with HTTP 200 responses.
- `harness.json`: five readiness, cleanup and Kubernetes API log entries.
- `verification.json`: three synthetic events from `logging-smoke-atlas-logging-smoke-zstgs`, including INFO and ERROR recognized by Cloud Logging.

The Harness export includes an `INFO httpx` request with HTTP 200 that Cloud Logging classified as ERROR. Inspect the message when troubleshooting; severity alone does not establish that a request failed. The synthetic ERROR is a controlled, handled exception from the verification Job.

The checks verify backend log ingestion and synthetic severity recognition. They do not establish full campaign execution or frontend/database log ingestion. The standalone verification bundle was prepared against application base commit `a0fe92d`; these records do not identify the image digest running in each application Pod.

See the [logging guide](../../logging.md) for commands and interpretation. The exports retain their original contents, including resource names and internal network addresses; no credentials or access tokens were found during review.
