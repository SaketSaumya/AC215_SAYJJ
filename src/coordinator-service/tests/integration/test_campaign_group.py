from atlas_coordinator.workflow.models import CampaignRecord
from atlas_coordinator.workflow.phases import Phase, Status


async def test_group_includes_only_same_request_and_owner(client, app):
    store = app.state.store
    for record in [
        CampaignRecord(id="primary", owner_id="dev-user", session_id="request", campaign_index=0,
                       status=Status.FINISHED, phase=Phase.DONE),
        CampaignRecord(id="sibling", owner_id="dev-user", session_id="request", campaign_index=1,
                       phase=Phase.EXECUTING),
        CampaignRecord(id="unrelated", owner_id="dev-user", session_id="another"),
        CampaignRecord(id="foreign", owner_id="admin", session_id="request"),
    ]:
        await store.create(record)
    response = await client.get("/api/v1/campaigns/sibling/group")
    assert response.status_code == 200
    data = response.json()
    assert data["session_id"] == "request"
    assert [x["campaign"]["id"] for x in data["items"]] == ["primary", "sibling"]
    assert data["items"][1]["campaign"]["phase"] == "EXECUTING"
    assert (await client.get("/api/v1/campaigns/foreign/group")).status_code == 403
    assert (await client.get("/api/v1/campaigns/missing/group")).status_code == 404
