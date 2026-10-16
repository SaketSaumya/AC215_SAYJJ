"""Campaign state storage. MemoryStore now; a Postgres store (shared/persistence) implements the same interface."""

from atlas_coordinator.store.base import StaleRecord, Store
from atlas_coordinator.store.memory import MemoryStore

__all__ = ["MemoryStore", "StaleRecord", "Store"]
