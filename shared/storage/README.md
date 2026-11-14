# atlas_storage

Shared local/GCS artifact interfaces. Coordinate ownership with Saumya and artifact-producing components. No component orchestration or mutable campaign state here. This is a library, not a container.

Add packaging metadata here when implementing the library; service Docker builds must install it from the root build context. No executable implementation is supplied yet.

The GCP bucket, workload identity and infrastructure verification are documented in [artifact storage setup](../../infra/kubernetes/artifacts/README.md). The current Kubernetes Executor implements GCS upload/download in `src/harness-service/atlas_harness/executor/k6/k8s_runtime.py` and passes downloaded files to the existing Processor. Infrastructure setup and that runtime implementation are separate from this placeholder library.
