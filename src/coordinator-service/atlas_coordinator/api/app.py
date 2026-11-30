"""FastAPI application: public API plus the background workflow runner, in one container."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from atlas_coordinator import __version__
from atlas_coordinator.api.errors import error_body, install_error_handlers
from atlas_coordinator.api.routers import ROUTERS
from atlas_coordinator.auth.google import GoogleVerifier, TokenVerifier
from atlas_coordinator.auth.origin import cross_site_reason, parse_origins
from atlas_coordinator.auth.service import SignInService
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
    verifier: TokenVerifier | None = None,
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
    if settings.auth_mode == "google":
        # Google sign-in (atlas_coordinator.auth). Tests pass a fake verifier, so they never call Google.
        app.state.sign_in = SignInService(settings, store, verifier or GoogleVerifier(settings.google_client_id))
        allowed_origins = parse_origins(settings.public_origins)
        auth_log = logging.getLogger("atlas_coordinator.auth")

        @app.middleware("http")
        async def refuse_cross_site_writes(request: Request, call_next):
            reason = cross_site_reason(request.method, request.url.path, request.headers, allowed_origins)
            if reason:
                auth_log.warning("cross-site request refused: %s %s (%s)", request.method, request.url.path, reason)
                return JSONResponse(error_body("CROSS_SITE_REQUEST", "this request must come from the ATLAS site"),
                                    status_code=403)
            return await call_next(request)

    install_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router)
    return app
