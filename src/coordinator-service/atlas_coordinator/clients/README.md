# Service clients

`gateway.py` is the single entry point: `await gateway.call("<operation>", request, campaign_id=...)`. It looks the operation up in `../operations.py`, adds the standard headers (campaign ID, idempotency key, token allowance) and sends it over HTTP (`http.py`) or to the built-in stubs (`stubs.py`), per service, from `ATLAS_STUB_SERVICES`. Never import atlas_agents or atlas_harness.
