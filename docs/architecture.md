# ATLAS architecture

ATLAS is four application services with shared typed contracts. The [application guide](ms4/application-design.md) documents the screens, API contracts and authentication; the [user manual](user-manual.md) covers operating the application.

```mermaid
flowchart LR
    Browser[Browser / Google sign-in] --> Public[Cloud Run frontend]
    Public --> Coordinator[GKE Coordinator]
    Coordinator <--> Agents[Agents: request, planning, provisioning, analysis]
    Coordinator --> Harness[Harness: validation, execution, evidence]
    Coordinator <--> Postgres[(PostgreSQL: state and ownership)]
    Coordinator <--> Mongo[(MongoDB: reports and experiments)]
    Harness --> Target[Isolated test target]
    Harness --> K6[k6 Kubernetes Jobs]
    K6 --> Target
    K6 --> GCS[(Cloud Storage metrics)]
    Harness --> GCS
```

Locally, Docker Compose replaces GKE, targets and k6 run as disposable containers, and raw metrics use a shared runtime directory. The public Cloud Run frontend and the GKE frontend are separate deployments of the same release. The Coordinator owns campaign state transitions; agents propose actions; the Harness enforces execution policy. Human approval authorizes the resolved campaign specification.

- [Coordinator and API](../src/coordinator-service/README.md)
- [Agents](../src/agents-service/README.md)
- [Harness](../src/harness-service/README.md)
- [Frontend](../src/frontend/README.md)
- [Persistence](../shared/persistence/README.md)
- [GKE deployment](../infra/kubernetes/application/README.md)
- [CI/CD, diagnostics and recovery](ci-cd.md)
- [Public access and release verification](../infra/cloud-run/README.md)

The Harness maintains a persistent execution registry and stays at one replica. Frontend replica scaling is demonstrated in [the MS5 evidence](ms5/scaling.md). Scaling it proves Kubernetes replica management; it does not prove end-to-end capacity scaling of the databases, workflow runner or Harness.

The fine-tuned request-extraction model has a separate [Vertex AI training and release pipeline](ms5/ml-release.md). The default application's Gemini path does not automatically consume that endpoint. Earlier milestone reports link to historical design documents at immutable Git commits where needed; those drafts are not the current implementation contract.
