"""MongoDB evidence store: collection names, connection and indexes.

Collections (database `atlas`), all keyed so that writes are idempotent upserts:

| Collection         | _id                         | One document per                                              |
|--------------------|-----------------------------|---------------------------------------------------------------|
| `experiments`      | experiment_id               | experiment: proposal, policy decisions, runs, evidence, feedback |
| `planning_results` | "<campaign_id>:<n>"         | planning call (PROPOSE / STOP / FAILED, with critique)        |
| `deployments`      | "<deployment_id>:<attempt>" | round deployment: Compose proposal, worker result, endpoints   |
| `reports`          | campaign_id                 | final report                                                  |

The coordinator is the only writer (user `atlas`); agents read with `atlas_agent_ro` (infra/compose/mongo-init).
"""

from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

EXPERIMENTS = "experiments"
PLANNING_RESULTS = "planning_results"
DEPLOYMENTS = "deployments"
REPORTS = "reports"

INDEXES: dict[str, list[list[tuple[str, int]]]] = {
    EXPERIMENTS: [[("campaign_id", ASCENDING), ("iteration", ASCENDING)], [("owner_id", ASCENDING)]],
    PLANNING_RESULTS: [[("campaign_id", ASCENDING), ("index", ASCENDING)]],
    DEPLOYMENTS: [[("campaign_id", ASCENDING), ("iteration", ASCENDING)]],
    REPORTS: [[("owner_id", ASCENDING)]],
}


def connect(url: str) -> AsyncMongoClient:
    """Lazy client: nothing is contacted until the first operation."""
    return AsyncMongoClient(url, tz_aware=True, serverSelectionTimeoutMS=5000, appname="atlas")


async def ensure_indexes(db: AsyncDatabase) -> None:
    for collection, indexes in INDEXES.items():
        for keys in indexes:
            await db[collection].create_index(keys)
