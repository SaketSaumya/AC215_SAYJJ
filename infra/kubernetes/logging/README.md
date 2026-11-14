# Logging verification

`smoke-job.yaml` runs a short, isolated log-collection check in namespace `atlas`. It emits synthetic JSON INFO/ERROR records and exits successfully. It does not change application Deployments or install another logging agent.

See the [Cloud Logging guide](../../../docs/ms3/logging.md) for real-service queries, verification of ingestion, evidence capture and troubleshooting. A successful Job alone does not prove Cloud Logging received the events.
