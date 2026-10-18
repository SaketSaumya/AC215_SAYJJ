"""ATLAS storage library.

- PostgreSQL (`schema`, `migrations`, `migrate`): the coordinator's transactional state. Users, sessions, platform
  settings, targets, campaigns (promoted columns + the full record as JSONB) and the event log.
- MongoDB (`documents`): the evidence store. One document per experiment (proposal, policy decisions, runs, evidence,
  analysis feedback), plus planning results, deployments and final reports.
- `history`: turns experiment documents into the Planning Agent's `ExperimentSummary` history. Read-only, so
  agents-service can use it with the `atlas_agent_ro` MongoDB user.
"""

__version__ = "0.1.0"
