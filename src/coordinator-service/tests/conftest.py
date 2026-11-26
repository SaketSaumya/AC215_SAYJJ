"""Test fixtures. Every test that uses `app` runs twice: on the in-memory stores and on PostgreSQL + MongoDB.

The database run needs both servers (e.g. `docker compose -f infra/compose/docker-compose.yml up -d postgres mongo`)
and their URLs; it is skipped otherwise:

    ATLAS_TEST_POSTGRES_URL=postgresql+asyncpg://atlas:atlas@localhost:5432/atlas_test
    ATLAS_TEST_MONGO_URL=mongodb://root:atlas-root@localhost:27017/?authSource=admin   # root: one database per test

Each database test starts from the migrated, seeded schema (campaigns truncated) and its own MongoDB database.
"""

import os
import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from atlas_coordinator.api.app import create_app
from atlas_coordinator.config import Settings

POSTGRES_URL = os.environ.get("ATLAS_TEST_POSTGRES_URL")
MONGO_URL = os.environ.get("ATLAS_TEST_MONGO_URL")
SEED_USERS = ("dev-user", "admin")


@pytest.fixture(scope="session")
def migrated_database() -> str:
    if not (POSTGRES_URL and MONGO_URL):
        pytest.skip("set ATLAS_TEST_POSTGRES_URL and ATLAS_TEST_MONGO_URL to run the database tests")
    from atlas_persistence.migrate import upgrade

    upgrade(POSTGRES_URL)  # Alembic; idempotent
    return POSTGRES_URL


@pytest.fixture(params=["memory", pytest.param("database", marks=pytest.mark.database)])
def backend(request) -> str:
    if request.param == "database":
        request.getfixturevalue("migrated_database")  # sync fixture: runs outside the event loop
    return request.param


@pytest.fixture
def settings(backend: str) -> Settings:
    """Both services stubbed, no waiting between polls, workflow driven manually with runner.run_until_idle()."""
    return Settings(
        stub_services="agents,harness",
        workflow_enabled=False,
        readiness_poll_seconds=0,
        run_poll_seconds=0,
        default_retry_after_seconds=0,
        store=backend,
        postgres_url=POSTGRES_URL or Settings.model_fields["postgres_url"].default,
        mongo_url=MONGO_URL or Settings.model_fields["mongo_url"].default,
        mongo_database=f"atlas_test_{uuid.uuid4().hex[:10]}",
        _env_file=None,
    )


async def reset_postgres(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE campaigns, campaign_events RESTART IDENTITY CASCADE"))
        await conn.execute(text("DELETE FROM targets WHERE owner_id IS NOT NULL"))
        await conn.execute(text("DELETE FROM users WHERE id <> ALL(:seed)"), {"seed": list(SEED_USERS)})
        await conn.execute(text("UPDATE platform_settings SET value = 'true'::jsonb WHERE key = 'launches_enabled'"))
    await engine.dispose()


@pytest.fixture
async def app(settings: Settings):
    if settings.store == "database":
        await reset_postgres(settings.postgres_url)
    application = create_app(settings)
    yield application
    if settings.store == "database":
        await application.state.documents.client.drop_database(settings.mongo_database)
    await application.state.store.close()
    await application.state.documents.close()


@pytest.fixture
def runner(app):
    return app.state.runner


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http
