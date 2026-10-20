"""Campaign-scoped read-only history using the existing shared evidence store."""

from atlas_persistence.documents import connect
from atlas_persistence.history import HistoryReader


class MongoEvidenceHistory:
    def __init__(self, url: str, database: str = "atlas"):
        # Compose supplies atlas_agent_ro, never the Coordinator's writer account.
        self.client = connect(url)
        self.reader = HistoryReader(self.client[database])

    async def history(self, campaign_id: str, limit: int = 20):
        return await self.reader.history(campaign_id, limit)

    async def close(self):
        await self.client.close()
