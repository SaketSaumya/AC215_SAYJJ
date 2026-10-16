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
from atlas_coordinator.store.base import Store
from atlas_coordinator.store.memory import MemoryStore
from atlas_coordinator.workflow.engine import Engine
from atlas_coordinator.workflow.runner import WorkflowRunner


def create_app(
    settings: Settings | None = None, *, store: Store | None = None, gateway: ServiceGateway | None = None
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = store or MemoryStore()
    gateway = gateway or ServiceGateway(settings)
    runner = WorkflowRunner(store, Engine(gateway, settings), settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.workflow_enabled:
            runner.start()
        yield
        await runner.stop()
        await gateway.aclose()

    app = FastAPI(title="ATLAS coordinator-service", version=__version__, lifespan=lifespan)
    app.state.settings, app.state.store, app.state.gateway, app.state.runner = settings, store, gateway, runner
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
