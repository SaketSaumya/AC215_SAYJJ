# atlas_persistence

Shared database models, repositories and migrations. Owner: Saumya, with harness owners for operation records. Coordinator owns campaign state; harness owns operation state; agent tools may receive read-only access. This is a library installed into applicable service images, not a container.

Add packaging metadata here when implementing the library; service Docker builds must install it from the root build context. No executable implementation is supplied yet.
