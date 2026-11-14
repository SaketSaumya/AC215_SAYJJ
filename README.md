# SAYJJ: ATLAS, a Guarded Agentic AI Platform for Systems Experimentation

AC215 (Harvard) course project, Team SAYJJ. Users state what to investigate about an HTTP service and the constraints; ATLAS plans, runs and analyzes budget-constrained load-testing experiments to characterize performance, estimate SLO-limited capacity and diagnose bottlenecks. A deterministic Coordinator orchestrates four reasoning agents (request understanding, experiment planning, provisioning, result analysis) and a rule-enforced Harness that validates, deploys and executes every experiment using local Docker Compose or opt-in Kubernetes deployment and k6 execution backends.

- `docs/architecture.md`: agreed system architecture, request contract, components, rules and Milestone 2 job split.
- `docs/reference/ATLAS_Complete_Workflow.pdf`: the team's decided end-to-end campaign workflow (rendered as Markdown in `docs/design/workflow.md`).
- `docs/design/`: detailed design for developers: workflow, decisions, code structure, contracts, database, REST API, Coordinator and kill switch, execution, agents and RAG, data flow, user flows, development guide and the low-level design template. Start with `docs/design/README.md`.
- `docs/datasets.md`: data sources, storage and draft evidence fields.
- `latex/sow.tex` builds `sow.pdf`, the Milestone 1 Statement of Work as submitted.
- `latex/proposal.tex` builds `proposal.pdf`, the full project proposal.
- Shared LaTeX style and team block: `latex/preamble.tex`, `latex/meta.tex`. Figures: `latex/figures/` (TikZ) and `latex/figures/ui/` (Figma screenshots).

Build: `cd latex && latexmk -pdf proposal.tex sow.tex`

## Run it

```bash
./scripts/start_local.sh     # from the repository root → http://localhost:3000
```

One command starts all seven containers: the frontend, the coordinator, agents-service, harness-service, PostgreSQL, MongoDB and a one-shot migration. Campaigns run real load tests: the harness deploys the service under test and runs k6 against it through the host's Docker Engine. [docs/user-manual.md](docs/user-manual.md) explains what each service and container does, how to use the app and the API, and how to run the checks.

## Code layout

Four application containers, one folder each ([layout guide](docs/design/code-structure.md)): `src/frontend/`, `src/coordinator-service/`, `src/agents-service/` and `src/harness-service/`, each with its own README, Dockerfile and tests. Shared contracts, persistence and artifact helpers live under `shared/`; the Compose file is in `infra/compose/`. Component ownership is listed in the layout guide.

Component guides: [Policy Validator](src/harness-service/atlas_harness/policy_validator/README.md), [Result Processor](src/harness-service/atlas_harness/result_processor/README.md), and [Result Analysis Agent](src/agents-service/atlas_agents/analysis/README.md). Analysis defaults to rules mode; its guide explains how to enable Gemini and check feedback.

For the GKE database deployment, see [PostgreSQL and MongoDB setup](infra/kubernetes/databases/README.md), including persistent storage, connection Secrets, migrations, and verification in namespace `atlas`.

[GCS artifact setup](infra/kubernetes/artifacts/README.md) documents the experiment bucket, workload access permissions, and Pod upload/readback check for the execution and processing integration.

### MS3 fine-tuning, experiment tracking and ML pipeline

A small open model (Qwen2.5-1.5B-Instruct with a LoRA adapter) is fine-tuned for request extraction on Vertex AI custom training and tracked in Weights & Biases. The code is in `ml/request-extraction/`. It is a tracked experiment: Gemini remains the production extractor.

- [Fine-tuning report](docs/ms3/finetuning-report.md): task, data, the training run, results against the base model and Gemini, the decision, W&B screenshots and how to reproduce the run.
- [Pipeline](docs/ms3/pipeline.md): the workflow as one Vertex AI pipeline (generate data, train and evaluate, check the metrics, merge the adapter) and how to run it.
- [Deployment evidence](docs/ms3/deployment-evidence.md): the model registered in the Model Registry and served from a Vertex AI endpoint, with console screenshots, a live request and logs.

### MS3 Kubernetes provisioning

See [target provisioning design, configuration and verification](docs/ms3/kubernetes-provisioning.md)
and [Kubernetes executor PR review](docs/ms3/remi-pr9-review.md). The Kubernetes
backend is opt-in; local Docker Compose remains the default.

### MS3 metrics storage and result processing

See [metrics storage and result processing](docs/ms3/metrics-and-results.md) for where a run's raw k6 output, run record and evidence are stored, how the Result Processor retrieves the raw metrics from GCS, and how to find a run's data.

### MS3 logging

See the [Cloud Logging guide](docs/ms3/logging.md) for scoped service/error queries, an isolated collection/severity check, and evidence capture. `scripts/cloud_logs.py` uses the existing GKE log collector and does not require changing application deployments.
