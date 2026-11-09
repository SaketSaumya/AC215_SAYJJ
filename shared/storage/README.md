# atlas_storage

Shared local/GCS artifact interfaces. Coordinate ownership with Saumya and artifact-producing components. No component orchestration or mutable campaign state here. This is a library, not a container.

Add packaging metadata here when implementing the library; service Docker builds must install it from the root build context. No executable implementation is supplied yet.

The GCP bucket, workload identity and infrastructure verification are documented in [artifact storage setup](../../infra/kubernetes/artifacts/README.md). Applications still need an upload/read adapter to use those resources; infrastructure setup is separate from this library's implementation.
