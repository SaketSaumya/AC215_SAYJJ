# atlas_contracts

Shared Pydantic request/response schemas and identifiers. Owner: Saumya with each component owner. No service implementations, database clients or cloud clients.

| Module | Contents | Owner |
|---|---|---|
| `campaign.py` | `CampaignSpec` (target, objective, SLO, workload, constraints) | Jiaqing (Remi) |
| `request.py` | `CampaignRequest`, `RequestDraft`, `RequestUnderstandingResult`, `CampaignValidationResult` | Jiaqing (Remi) |
| `provisioning.py`, `compose.py` | `ProvisioningContext`, `ProvisioningResult`, `AuthorizedProvisioning`, `ProvisioningWorkerResult`; Compose rendering and checks | Akul |
| `experiment.py`, `planning.py`, `execution.py` | Experiment specifications, planning context/history/results, execution requests and lifecycle records | Lareina / service integration |
| `analysis.py` | `AnalysisContext`, `ExperimentFeedback`, structured model output, and `AnalysisResult` | Yuanke |
| `image_archive.py` | Docker image archive validation | Akul |

Policy and evidence HTTP models currently live in `src/coordinator-service/atlas_coordinator/messages.py` (`PolicyRequest`/`PolicyReply`, `EvidenceRequest`/`EvidenceReply`). `policy.py` is a placeholder, not the active policy interface. Analysis uses the shared models above; its evidence field accepts the existing evidence dictionary.

**Installing.** The library is a small package (`pyproject.toml`), so a service can depend on it as a path dependency, as `coordinator-service` does:

```toml
[project]
dependencies = ["atlas-contracts"]

[tool.uv.sources]
atlas-contracts = { path = "../../shared/contracts", editable = true }
```

The repository-root `conftest.py` (sys.path) keeps working for the root test suite. Service Docker builds use the repository root as build context and copy `shared/contracts` next to the service, keeping the same relative path.
