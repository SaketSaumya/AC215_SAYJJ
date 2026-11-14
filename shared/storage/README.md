# atlas_storage

Shared local/GCS artifact interfaces. Coordinate ownership with Saumya and artifact-producing components. No component orchestration or mutable campaign state here. This is a library, not a container.

Add packaging metadata here when implementing the library; service Docker builds must install it from the root build context. No executable implementation is supplied yet.

The GCP bucket, workload identity and infrastructure verification are documented in [artifact storage setup](../../infra/kubernetes/artifacts/README.md). The current Kubernetes Executor implements GCS upload/download in `src/harness-service/atlas_harness/executor/k6/k8s_runtime.py`; the Result Processor reuses that download client to fetch raw metrics whose local copy is missing (`result_processor/retrieval.py`, see [metrics storage and result processing](../../docs/ms3/metrics-and-results.md)). Both live in harness-service. Infrastructure setup and those implementations are separate from this placeholder library, which is still needed only if another service has to read or write artifacts.
