# Low-Level Design: <Component name>

Copy this file to `docs/design/lld/<component>.md` (same folder) and fill it in. Keep it short: tables and diagrams over prose. MS2 requires each owner to cover responsibility, data schema, workflow, and technology stack with justification.

| | |
|---|---|
| Owner | |
| Container and code | e.g. `src/harness-service/atlas_harness/<component>/`, plus your router in `src/coordinator-service/atlas_coordinator/api/routers/` and your internal route |
| Status | draft / in review / accepted |
| Interface | link to the Protocol in [contracts.md](../contracts.md#13-component-interfaces) |

## 1. Responsibility

What this component does, in three to five bullet points. What it explicitly does **not** do.

## 2. Inputs and outputs

| Direction | Contract | Notes (fields you rely on, fields you add) |
|---|---|---|
| In | | |
| Out | | |

Any proposed contract changes (follow the [change process](../contracts.md#14-changing-a-contract)).

## 3. Data schema

Tables, columns, artifacts or vector-store collections this component needs. Say whether the Coordinator persists them (the default) or the component writes them itself (needs a reason).

## 4. API endpoints and UI

| Endpoint | Request | Response | Notes |
|---|---|---|---|
| | | | |

Which screens or panels show this component, and what the user can do there ([user-interaction.md](../user-interaction.md)).

## 5. Workflow

A Mermaid sequence or flowchart of the main path, followed by the failure paths:

| Failure | Detection | Behavior |
|---|---|---|
| | | |

## 6. Technology and justification

| Choice | Why | Alternatives considered |
|---|---|---|
| | | |

For agents: model, ADK structure, prompts, tools and their permissions, how outputs are validated.

## 7. Limits and safety

Which human-defined rules ([architecture.md §4](../../architecture.md#4-human-defined-rules-enforced-outside-the-agents)) this component enforces or relies on.

## 8. Testing

| Test | Type | What it proves |
|---|---|---|
| | unit / integration / live | |

## 9. Plan

| Milestone | Deliverable |
|---|---|
| MS2 (10/20) | |
| MS3 (11/12) | |

## 10. Open questions
