import httpx
import pytest

from atlas_coordinator.api.app import create_app
from atlas_coordinator.config import Settings


@pytest.fixture
def settings() -> Settings:
    """Both services stubbed, no waiting between polls, workflow driven manually with runner.run_until_idle()."""
    return Settings(
        stub_services="agents,harness",
        workflow_enabled=False,
        readiness_poll_seconds=0,
        run_poll_seconds=0,
        default_retry_after_seconds=0,
        _env_file=None,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def runner(app):
    return app.state.runner


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http
