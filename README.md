# SAYJJ: ATLAS, a Guarded Agentic AI Platform for Systems Experimentation

AC215 (Harvard) course project, Team SAYJJ. Users state what to investigate about an HTTP service and the constraints; ATLAS plans, runs and analyzes budget-constrained load-testing experiments to characterize performance, estimate SLO-limited capacity and diagnose bottlenecks. A deterministic Coordinator orchestrates four reasoning agents (request understanding, experiment planning, provisioning, result analysis) and a rule-enforced Harness that validates, deploys and executes every experiment in isolated Kubernetes sandboxes.

- `docs/architecture.md`: agreed system architecture, request contract, components, rules and Milestone 2 job split.
- `docs/reference/ATLAS_Complete_Workflow.pdf`: the team's decided end-to-end campaign workflow (rendered as Markdown in `docs/design/workflow.md`).
- `docs/design/`: detailed design for developers: workflow, decisions, code structure, contracts, database, REST API, Coordinator and kill switch, execution, agents and RAG, data flow, user flows, development guide and the low-level design template. Start with `docs/design/README.md`.
- `docs/datasets.md`: data sources, storage and draft evidence fields.
- `latex/sow.tex` builds `sow.pdf`, the Milestone 1 Statement of Work as submitted.
- `latex/proposal.tex` builds `proposal.pdf`, the full project proposal.
- Shared LaTeX style and team block: `latex/preamble.tex`, `latex/meta.tex`. Figures: `latex/figures/` (TikZ) and `latex/figures/ui/` (Figma screenshots).

Build: `cd latex && latexmk -pdf proposal.tex sow.tex`

## Developer starter folders

The repository now has a [four-container folder scaffold](docs/design/code-structure.md): `src/frontend/`, `src/agents-service/`, `src/harness-service/` and `src/coordinator-service/`. Shared contracts, persistence and artifact helpers live under `shared/`. Component ownership is listed in the layout guide. This is a source-layout scaffold; service runtimes, Dockerfiles and Compose wiring are not implemented yet.
