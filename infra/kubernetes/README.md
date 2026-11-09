# Platform deployment manifests

Deployment configuration for the four ATLAS application services. Keep these separate from dynamically generated target-service manifests.

[Database setup](databases/README.md) contains the PostgreSQL/MongoDB StatefulSets, persistent disks, internal Services, credential bootstrap, and verification steps for namespace `atlas` in project `atlas-513600`. Application deployments consume the generated Coordinator/Agents connection Secrets; they are not modified by the database bundle.

[Artifact storage setup](artifacts/README.md) records the GCS bucket and Workload Identity bindings, plus an isolated upload/readback Job. It does not change application Deployments or add application GCS adapters.
