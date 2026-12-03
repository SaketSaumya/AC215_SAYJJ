# User Interaction

Screens, user flows and the request sequences behind them. The frontend is a React + TypeScript app ([D22](decisions.md#d22-react-frontend)) that talks to the backend only through the [REST API](api.md). The screens follow the Figma designs (`latex/figures/ui/`). The frontend belongs to **everyone**: each member builds the screens or panels for their own components, on top of a shared app shell (layout, navigation, sign-in, API client, health indicator).

## 1. Screens

| Screen | Purpose | Main API calls | Built by |
|---|---|---|---|
| Sign in | Sign in with Google (`ATLAS_AUTH_MODE=google`) or development login (`dev`, the default). In google mode the session is an HttpOnly cookie, the role comes from the coordinator, and an ended session returns here | `GET /auth/config`, `GET /auth/nonce`, `POST /auth/google` or `POST /auth/dev-login`, `GET /me`, `POST /auth/logout` | Saumya (app shell) |
| New test: Describe | Pick a target, describe the goal in natural language, optionally paste or edit a JSON spec, optionally fix the service configuration (CPU, memory, replicas) | `GET /targets`, `POST /campaigns` | Jiaqing (form), Akul (target picker, service configuration) |
| Clarification | The agent's questions with the draft so far (found vs. missing fields) and the round number (at most 3) | `GET /campaigns/{id}/messages`, `GET /draft`, `POST /messages` | Jiaqing |
| Test plan | Review the accepted spec: target and service configuration (marked "from you" or "chosen per experiment"), objective, SLOs, precision, workload, limits, budget, defaults applied, validation issues and resource estimate. Approve, edit or decline | `GET /campaigns/{id}`, `GET /campaigns/{id}/specs/{v}`, `POST /approve`, `POST /decline` | Jiaqing |
| Live run | Phase, health indicator, event timeline, the two parallel branches of the round (experiment: planning, critique, policy; service: manifests, validation, deployment), current service configuration, current run, estimate and interval, latest feedback, charts (achieved vs. offered rate, p95 vs. rate, CPU if available), remaining budget, **Stop** button | polling `GET /campaigns/{id}`, `GET /events?after=`, `GET /experiments`, `GET /deployments`; `POST /stop` | Saumya (phase, timeline, Stop), Lareina (experiment, planning, run, load charts), Akul (deployment and manifests), Yuanke (estimate, feedback, SLO results) |
| Results | Final report: estimate and uncertainty, limits, findings with linked experiments, unverified hypotheses, all experiments with execution status, quality and SLO results, stop reason, artifact downloads | `GET /campaigns/{id}/report`, `GET /runs/{id}/artifacts/{name}` | Yuanke (estimate, findings, hypotheses), Lareina (experiments, artifacts), Saumya (report layout) |
| History | All of the user's campaigns with status, headline result and health; filter by status | `GET /campaigns?status=` | Saumya |

## 2. Screen flow

```mermaid
flowchart LR
    SI["Sign in"] --> H["History"]
    H -- "New test" --> D["Describe"]
    H -- "open campaign" --> R{"campaign status"}
    D -- "submit" --> W["Working…<br/>(understanding, validating)"]
    W -- "INCOMPLETE" --> C["Clarification"]
    C -- "answer" --> W
    W -- "ACCEPTED" --> P["Test plan"]
    W -- "BLOCKED" --> C
    W -- "REJECTED / UNSUPPORTED" --> RS["Results<br/>(reason)"]
    P -- "edit" --> D
    P -- "approve" --> L["Live run"]
    P -- "decline" --> H
    L -- "Stop" --> L
    L -- "final status" --> RS
    RS --> H
    R -- "active" --> L
    R -- "waiting for user" --> P
    R -- "final" --> RS
```

## 3. Health indicator (the mascot)

The API computes `health` (`green`, `amber`, `red`) so that every screen shows the same thing. The frontend shows it through the ATLAS mascot, a figure holding up a globe of services (`src/frontend/src/components/Atlas.tsx`): calm when idle, straining while a campaign runs, cheering when it passes, sweating with a cracked globe on amber, and sparking on red. Small sizes show only the globe mark, coloured by health.

| Health | Shown when |
|---|---|
| Green | Running normally; or `FINISHED` with `OBJECTIVE_REACHED` |
| Amber | Waiting for the user (`NEEDS_INPUT`, `AWAITING_APPROVAL`); experiment deferred (branch A waiting); the latest evidence is `PARTIAL` or `INVALID`; a proposal or manifests were rejected and the planner is replanning; more than 80 % of any budget line used; or `FINISHED` with another stop reason (budget, no feasible experiment, insufficient information) |
| Red | A run failed or timed out; provisioning failed (manifests rejected or not ready); or the campaign ended `FAILED` or `CANCELLED` |

## 4. Sequences

### Submit and clarify

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Frontend
    participant API
    participant DB as PostgreSQL
    participant CO as Coordinator
    participant RU as Request Understanding

    U->>FE: describe goal, pick target, optional JSON
    FE->>API: POST /campaigns
    API->>DB: insert campaign (ACTIVE, UNDERSTANDING), event
    API-->>FE: 202 CampaignDetail
    CO->>DB: claim
    CO->>RU: CampaignRequest (round 1)
    RU-->>CO: INCOMPLETE (questions + draft)
    CO->>DB: save draft, agent questions, phase NEEDS_INPUT
    FE->>API: GET /events?after=n (polling)
    API-->>FE: clarification.requested
    FE->>U: show questions
    U->>FE: answer
    FE->>API: POST /campaigns/{id}/messages
    API->>DB: user message, phase UNDERSTANDING (round 2)
    CO->>RU: CampaignRequest (round 2, answer + saved draft)
    RU-->>CO: RESOLVED + spec
    CO->>DB: spec v1, validation ACCEPTED, phase AWAITING_APPROVAL
    API-->>FE: approval.requested (polling)
```

### Approve, run and monitor

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Frontend
    participant API
    participant DB as PostgreSQL
    participant CO as Coordinator

    FE->>API: GET /campaigns/{id}/specs/1
    FE->>U: plan, assumptions, estimate
    U->>FE: Approve
    FE->>API: POST /approve {spec_version: 1}
    API->>DB: approved_spec_version = 1, phase PLANNING
    API-->>FE: 200
    loop every 2 s while active
        FE->>API: GET /events?after=n
        API-->>FE: new events
        FE->>API: GET /campaigns/{id} (and /experiments when evidence arrives)
        FE->>U: update status, charts, budget
    end
    CO->>DB: … rounds: plan, admit, provision, run, clean up, process, analyze … status FINISHED
    FE->>API: GET /campaigns/{id}/report
    FE->>U: Results screen
```

### Stop (kill switch)

```mermaid
sequenceDiagram
    actor U as User
    participant FE as Frontend
    participant API
    participant DB as PostgreSQL
    participant SV as Supervisor
    participant SB as Sandbox

    U->>FE: Stop (confirm dialog)
    FE->>API: POST /campaigns/{id}/stop
    API->>DB: stop_requested_at, event stop.requested
    API-->>FE: 202
    SV->>DB: find stop requests (every 2 s)
    SV->>SB: cancel k6 job, remove target and network
    SV->>DB: executions cancelled, reservations released, stop_reason cancelled
    Note over DB: Coordinator writes the partial final report, status CANCELLED
    FE->>API: GET /events (polling)
    API-->>FE: campaign.stopped
    FE->>U: red eyes, partial results
```

## 5. UI behavior rules

1. The Stop button is visible while the campaign is `ACTIVE` and asks for confirmation. After a stop is requested, the UI shows "Stopping…" until the `campaign.cancelled` event arrives.
2. Approve always sends the `spec_version` shown on screen. A `409 STALE_SPEC_VERSION` reloads the plan.
3. Values the user gave are marked "from you" on the Test plan screen; documented defaults are marked "default" (`defaults_applied`); service settings left open are marked "chosen per experiment".
4. Stopped and failed campaigns still get a final report with the evidence gathered so far.
5. Hypotheses are always labeled "unverified". Findings link to the experiments they cite.
6. The three evidence outcomes are shown separately: the run executed, the measurement is valid, the SLO passed.
7. Users see only their own campaigns; an admin view lists all of them.
