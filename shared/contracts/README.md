# atlas_contracts

Shared Pydantic request/response schemas and identifiers. Owner: Saumya with each component owner. No service implementations, database clients or cloud clients.

| Module | Contents | Owner |
|---|---|---|
| `campaign.py` | `CampaignSpec` (target, objective, SLO, workload, constraints) | Jiaqing (Remi) |
| `request.py` | `CampaignRequest`, `RequestDraft`, `RequestUnderstandingResult`, `CampaignValidationResult` | Jiaqing (Remi) |
| `provisioning.py`, `compose.py` | `ProvisioningContext`, `ProvisioningResult`, `AuthorizedProvisioning`, `ProvisioningWorkerResult`; Compose rendering and checks | Akul |
| others | placeholders until their owners publish them (the coordinator uses draft messages meanwhile) | |

**Installing.** The library is a small package (`pyproject.toml`), so a service can depend on it as a path dependency, as `coordinator-service` does:

```toml
[project]
dependencies = ["atlas-contracts"]

[tool.uv.sources]
atlas-contracts = { path = "../../shared/contracts", editable = true }
```

The repository-root `conftest.py` (sys.path) keeps working for the root test suite. Service Docker builds use the repository root as build context and copy `shared/contracts` next to the service, keeping the same relative path.
