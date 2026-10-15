# Request Validator

**Owner:** Jiaqing (Remi). **Design:** [Request Understanding & Validation LLD](../../../../docs/design/lld/request.md) ([original on HackMD](https://hackmd.io/XgUbEBolRlCEihf9sVXxpQ?view))

Deterministic checks on the `CampaignSpec`s of one request, once, before any experiment runs. It reports every failed check: `BLOCKED` if the user can fix it, `REJECTED` if it is not allowed (unsupported target, not authorized), otherwise `ACCEPTED` with the specs.

| File | Purpose |
|---|---|
| `validator.py` | `RequestValidator.validate(request_id, user_id, specs, total_budget_usd)`: schema, scope, constraints against `PlatformLimits`, per-second cost, one shared target, campaign budgets within the total, at most 5 campaigns, authorization, endpoint reachability |

Docker images are not probed: nothing is running before provisioning, and the Provisioning Worker checks readiness. Image ownership (`AllowAllOwnership`) and the endpoint health check (`no_probe`) are placeholders until the database and network clients exist. `PlatformLimits` will be replaced by the shared `PlatformPolicy`. Issue fields name the campaign, e.g. `specs[1].slo`.

Manifest validation is deliberately not part of this component (open issues #3 and #12).

## Tests

From the repo root:

```bash
PYTHONPATH=shared/contracts:src/harness-service \
  uv run --python 3.12 --with pydantic --with pytest python -m pytest src/harness-service/tests/unit
```

To see it validate real Gemini output, run the demo described in the [Request Understanding README](../../../agents-service/atlas_agents/request_understanding/README.md#demo-with-real-gemini) (needs `GEMINI_API_KEY`).
