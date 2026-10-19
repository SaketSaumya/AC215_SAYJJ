"""FastAPI application: public API plus the background workflow runner, in one container."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from atlas_coordinator import __version__
from atlas_coordinator.api.errors import install_error_handlers
from atlas_coordinator.api.routers import ROUTERS
from atlas_coordinator.clients.gateway import ServiceGateway
from atlas_coordinator.config import Settings, get_settings
from atlas_coordinator.store.base import DocumentStore, Store
from atlas_coordinator.store.memory import MemoryDocuments, MemoryStore
from atlas_coordinator.workflow.engine import Engine
from atlas_coordinator.workflow.runner import WorkflowRunner


def build_stores(settings: Settings) -> tuple[Store, DocumentStore]:
    """ATLAS_STORE=database: PostgreSQL (campaign state) + MongoDB (evidence store); otherwise in memory."""
    if settings.store == "database":
        from atlas_coordinator.store.mongo import MongoDocuments  # imported lazily: drivers only when used
        from atlas_coordinator.store.postgres import PostgresStore

        return PostgresStore(settings.postgres_url), MongoDocuments(settings.mongo_url, settings.mongo_database)
    return MemoryStore(), MemoryDocuments()


def create_app(
    settings: Settings | None = None,
    *,
    store: Store | None = None,
    documents: DocumentStore | None = None,
    gateway: ServiceGateway | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if store is None or documents is None:
        default_store, default_documents = build_stores(settings)
        store, documents = store or default_store, documents or default_documents
    gateway = gateway or ServiceGateway(settings)
    runner = WorkflowRunner(store, Engine(gateway, settings, documents), settings, documents=documents)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.store == "database" and settings.migrate_on_start:
            import asyncio

            from atlas_persistence.migrate import upgrade

            await asyncio.to_thread(upgrade, settings.postgres_url)  # Alembic runs its own event loop
        if settings.workflow_enabled:
            runner.start()
        yield
        await runner.stop()
        await gateway.aclose()
        await store.close()
        await documents.close()

    app = FastAPI(title="ATLAS coordinator-service", version=__version__, lifespan=lifespan)
    app.state.settings, app.state.store, app.state.gateway, app.state.runner = settings, store, gateway, runner
    app.state.documents = documents
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router)
    return app
