# Database migrations

One shared Alembic history for PostgreSQL, maintained by Saumya. Service containers must not create conflicting schema versions: run `python -m atlas_persistence.migrate` (the Compose `migrate` service) before starting the coordinator.

To add a migration: change `atlas_persistence/schema.py`, then add `versions/NNNN_<what>.py` with explicit `op.*` calls (copy the style of `0001_initial.py`) and a test. MongoDB needs no migrations; its indexes are created by `documents.ensure_indexes()` on first use.
