# Platform deployment manifests

Deployment configuration for the four ATLAS application services. Keep these separate from dynamically generated target-service manifests.

[Logging verification](logging/README.md) provides a synthetic INFO/ERROR Job. The [operations guide](../../docs/ms3/logging.md) explains how to find real application logs and verify collection in Cloud Logging.

[Database setup](databases/README.md) contains the PostgreSQL/MongoDB StatefulSets, persistent disks, internal Services, credential bootstrap, and verification steps for namespace `atlas` in project `atlas-513600`. Application deployments consume the generated Coordinator/Agents connection Secrets; they are not modified by the database bundle.

[Artifact storage setup](artifacts/README.md) records the GCS bucket and Workload Identity bindings, plus an isolated upload/readback Job. It does not change application Deployments or add application GCS adapters.

The application deployment must also configure the Harness backend, persistent runtime directory and namespace-scoped [executor](harness/executor-rbac.yaml) / [target provisioning](provisioning/target-rbac.yaml) permissions. See [Kubernetes provisioning](../../docs/ms3/kubernetes-provisioning.md) for the integrated workflow.
