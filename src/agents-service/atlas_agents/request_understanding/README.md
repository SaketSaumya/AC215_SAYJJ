# Request Understanding agent

**Owner:** Jiaqing (Remi).

Add `agent.py` for the ADK agent, component logic, and deterministic checks here. Keep prompts under `prompts/`. Import input/output models from `atlas_contracts`; do not duplicate schemas. The internal API invokes this component, and the coordinator persists its returned result.

Contract details remain in `docs/design/contracts.md` and unresolved decisions in `docs/design/open-issues.md`. The provisioning branch cannot depend on the current planning result.
