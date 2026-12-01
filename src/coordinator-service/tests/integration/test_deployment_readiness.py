"""Internal release-readiness checks in Google mode, including real database revisions."""

from pathlib import Path

from alembic.script import ScriptDirectory
import pytest


@pytest.fixture
def settings(settings, backend):
    return settings.model_copy(update={"auth_mode": "google", "google_client_id": "ci.apps.googleusercontent.com"})


async def test_schema_endpoint_reads_database_revision_without_sign_in(client, settings):
    response = await client.get("/readyz/schema")
    if settings.store == "memory":
        assert response.status_code == 503
    else:
        migrations = Path(__file__).resolve().parents[4] / "shared/persistence/atlas_persistence/migrations"
        assert response.status_code == 200
        assert response.json() == {"revisions": sorted(ScriptDirectory(str(migrations)).get_heads())}


async def test_schema_error_is_sanitized_and_regular_probe_never_queries_schema(client, app, monkeypatch):
    async def unavailable():
        raise RuntimeError("private-database-connection-detail")

    monkeypatch.setattr(app.state.store, "schema_revisions", unavailable)
    response = await client.get("/readyz/schema")
    assert response.status_code == 503
    assert "private-database" not in response.text
    assert (await client.get("/readyz")).status_code == 200
    assert (await client.get("/readyz/campaigns")).json() == {"active_campaigns": 0}
