# atlas_persistence

Storage library shared by the services (a library, not a container). Owner: Saumya. Design: [database.md](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/database.md), decision [D21](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/decisions.md#d21-postgresql--mongodb-history-from-the-evidence-store).

| Module | What |
|---|---|
| `schema.py` | PostgreSQL tables (SQLAlchemy 2.0 Core): `users`, `user_sessions`, `platform_settings`, `targets`, `campaigns`, `campaign_events` |
| `migrations/` | Alembic history (`versions/0001_initial.py` creates the tables and the development seed) |
| `migrate.py` | `python -m atlas_persistence.migrate [URL]`: apply migrations (default `$ATLAS_POSTGRES_URL`) |
| `documents.py` | MongoDB evidence store: collection names (`experiments`, `planning_results`, `deployments`, `reports`), client, indexes |
| `history.py` | `summarize_experiment()` → `ExperimentSummary`; `HistoryReader` (read-only) → the Planning Agent's `PlanningContext.history` |

Who writes: the coordinator writes both stores in MS2 (`src/coordinator-service/atlas_coordinator/store/`). agents-service must only read, with the MongoDB user `atlas_agent_ro`.

For the GKE deployment, see [database setup](../../infra/kubernetes/databases/README.md). The database bundle retains the existing PostgreSQL/MongoDB split and runs the existing Alembic migrations from the Coordinator image. It supplies separate Coordinator and read-only Analysis connection Secrets.

Install as a path dependency (as coordinator-service does):

```toml
[project]
dependencies = ["atlas-persistence"]

[tool.uv.sources]
atlas-persistence = { path = "../../shared/persistence", editable = true }
```
