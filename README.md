# SAYJJ: ATLAS, a Guarded Agentic AI Platform for Systems Experimentation

AC215 (Harvard) course project, Team SAYJJ. Users state what to investigate about an HTTP service and the constraints; ATLAS plans, runs and analyzes budget-constrained load-testing experiments to characterize performance, estimate SLO-limited capacity and diagnose bottlenecks. A deterministic Coordinator orchestrates four reasoning agents (request understanding, experiment planning, provisioning, result analysis) and a rule-enforced Harness that validates, deploys and executes every experiment using local Docker Compose deployments and k6 containers. Kubernetes/cloud deployment remains a later target.

- `docs/architecture.md`: agreed system architecture, request contract, components, rules and Milestone 2 job split.
- `docs/reference/ATLAS_Complete_Workflow.pdf`: the team's decided end-to-end campaign workflow (rendered as Markdown in `docs/design/workflow.md`).
- `docs/design/`: detailed design for developers: workflow, decisions, code structure, contracts, database, REST API, Coordinator and kill switch, execution, agents and RAG, data flow, user flows, development guide and the low-level design template. Start with `docs/design/README.md`.
- `docs/datasets.md`: data sources, storage and draft evidence fields.
- `latex/sow.tex` builds `sow.pdf`, the Milestone 1 Statement of Work as submitted.
- `latex/proposal.tex` builds `proposal.pdf`, the full project proposal.
- Shared LaTeX style and team block: `latex/preamble.tex`, `latex/meta.tex`. Figures: `latex/figures/` (TikZ) and `latex/figures/ui/` (Figma screenshots).

Build: `cd latex && latexmk -pdf proposal.tex sow.tex`

## Milestone 2

**Start with the [MS2 report](docs/milestone2.md)** for scope, setup, architecture, end-to-end evidence, mock-ups and team contributions. The [documentation index](docs/README.md) links the detailed design and source material.

- [Submission checklist and template comparison](docs/milestone2-submission.md).
- [Data/versioning inventory](docs/milestone2-data-management.md).
- [Team application screenshots](application_screenshots/README.md).
- [Recorded end-to-end run](screenshots/quickpizza-2026-10-20/README.md) and [sanitized application/k6 logs](logs/quickpizza-2026-10-20/README.md).

The code keeps its existing service layout; no code folders were moved to match template names. The final grading branch must be named `milestone2`, and the submitted SHA must include the finished documentation and implementation changes.

## Run it

```bash
./scripts/start_local.sh     # from the repository root → http://localhost:3000
```

One command starts all seven containers: the frontend, the coordinator, agents-service, harness-service, PostgreSQL, MongoDB and a one-shot migration. Campaigns run real load tests: the harness deploys the service under test and runs k6 against it through the host's Docker Engine. [docs/user-manual.md](docs/user-manual.md) explains what each service and container does, how to use the app and the API, and how to run the checks.

## Code layout

Four application containers, one folder each ([layout guide](docs/design/code-structure.md)): `src/frontend/`, `src/coordinator-service/`, `src/agents-service/` and `src/harness-service/`, each with its own README, Dockerfile and tests. Shared contracts, persistence and artifact helpers live under `shared/`; the Compose file is in `infra/compose/`. Component ownership is listed in the layout guide.

Component guides: [Policy Validator](src/harness-service/atlas_harness/policy_validator/README.md), [Result Processor](src/harness-service/atlas_harness/result_processor/README.md), and [Result Analysis Agent](src/agents-service/atlas_agents/analysis/README.md). Analysis defaults to rules mode; its guide explains how to enable Gemini and check feedback.
