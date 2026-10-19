"""MongoDB DocumentStore: the evidence store (collections in atlas_persistence.documents).

`sync` upserts the projection of a campaign record (store/projection.py); `history` reads the Planning Agent's
history through atlas_persistence.history.HistoryReader, the same read-only code agents-service can use.
"""

from pymongo import ReplaceOne

from atlas_contracts.planning import ExperimentSummary
from atlas_persistence.documents import connect, ensure_indexes
from atlas_persistence.history import DEFAULT_LIMIT, HistoryReader

from atlas_coordinator.store.projection import campaign_documents
from atlas_coordinator.util import utcnow
from atlas_coordinator.workflow.models import CampaignRecord


class MongoDocuments:
    def __init__(self, url: str, database: str = "atlas") -> None:
        self.client = connect(url)
        self.db = self.client[database]
        self.reader = HistoryReader(self.db)
        self._indexed = False

    async def _ready(self) -> None:
        if not self._indexed:
            await ensure_indexes(self.db)
            self._indexed = True

    async def sync(self, record: CampaignRecord) -> None:
        await self._ready()
        now = utcnow()
        for collection, docs in campaign_documents(record).items():
            if docs:
                writes = [ReplaceOne({"_id": d["_id"]}, {**d, "updated_at": now}, upsert=True) for d in docs]
                await self.db[collection].bulk_write(writes, ordered=False)

    async def history(self, campaign_id: str, limit: int = DEFAULT_LIMIT) -> list[ExperimentSummary]:
        await self._ready()
        return await self.reader.history(campaign_id, limit)

    async def close(self) -> None:
        await self.client.close()
