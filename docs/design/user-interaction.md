# User Interaction

Screens, user flows and the request sequences behind them. The frontend is a Reflex app ([D9](decisions.md#d9-reflex-for-the-frontend)) that talks to the backend only through the [REST API](api.md). The screens follow the Figma designs (`latex/figures/ui/`). The frontend belongs to **everyone**: each member builds the screens or panels for their own components, on top of a shared app shell (layout, navigation, sign-in, API client, health indicator).

## 1. Screens

| Screen | Purpose | Main API calls | Built by |
|---|---|---|---|
| Sign in | Development login (MS2); Google sign-in later | `POST /auth/dev-login`, `GET /me` | Saumya (app shell) |
| New test: Describe | Pick a target, describe the goal in natural language, optionally paste or edit a JSON spec | `GET /targets`, `POST /campaigns` | Jiaqing (form), Akul (target picker) |
| Clarification | Chat-style questions from the agent, with suggested answers | `GET /campaigns/{id}/messages`, `POST /campaigns/{id}/messages` | Jiaqing |
| Test plan | Review the accepted spec: objective, SLO, precision, workload, limits, budget, the agent's assumptions and discoveries, validation warnings and resource estimate. Approve, edit or decline | `GET /campaigns/{id}`, `GET /campaigns/{id}/specs/{v}`, `POST /approve`, `POST /decline` | Jiaqing |
| Live run | Status, health indicator, event timeline, campaign plan, current execution, current estimate and interval, latest analysis and critic feedback, charts (achieved vs. offered rate, p95 vs. rate, CPU if available), budget bars, **Stop** button | polling `GET /campaigns/{id}`, `GET /events?after=`, `GET /experiments`; `POST /stop` | Saumya (status, timeline, Stop), Jiayu (plan, current execution, load charts), Yuanke (estimate, analysis, critic feedback), Akul (deployment status) |
| Results | Final report: estimate and uncertainty, limits, findings with linked experiments, unverified hypotheses, valid and invalid experiments, stop reason, artifact downloads | `GET /campaigns/{id}/report`, `GET /executions/{id}/artifacts/{name}` | Yuanke (estimate, findings, hypotheses), Jiayu (experiments, artifacts), Saumya (report layout) |
| History | All of the user's campaigns with status, headline result and health; filter by status | `GET /campaigns?status=` | Saumya |

## 2. Screen flow

```mermaid
flowchart LR
    SI["Sign in"] --> H["History"]
    H -- "New test" --> D["Describe"]
    H -- "open campaign" --> R{"campaign status"}
    D -- "submit" --> W["Working…<br/>(understanding, validating)"]
    W -- "needs_clarification" --> C["Clarification"]
    C -- "answer" --> W
    W -- "awaiting_approval" --> P["Test plan"]
    W -- "blocked" --> C
    W -- "rejected" --> RS["Results<br/>(reason)"]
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

## 3. Health indicator (the skull's eyes)

The API computes `health` (`green`, `amber`, `red`) so that every screen shows the same thing.

| Health | Shown when |
|---|---|
| Green | Running normally; or completed with the objective met |
| Amber | Waiting for the user (clarification or approval); queued (`DEFERRED`); the latest evidence is `INVALID`; a proposal was rejected and is being replanned; more than 80 % of any budget line used; or finished as `budget_exhausted` |
| Red | An execution failed or timed out; the target failed readiness; or finished as `failed`, `rejected` or `stopped` |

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
    API->>DB: insert campaign (understanding), event
    API-->>FE: 202 CampaignDetail
    CO->>DB: claim
    CO->>RU: CampaignRequest
    RU-->>CO: INCOMPLETE + questions
    CO->>DB: agent message, status needs_clarification
    FE->>API: GET /events?after=n (polling)
    API-->>FE: clarification.requested
    FE->>U: show questions
    U->>FE: answer
    FE->>API: POST /campaigns/{id}/messages
    API->>DB: user message, status understanding
    CO->>RU: CampaignRequest (with conversation)
    RU-->>CO: RESOLVED + spec
    CO->>DB: spec v1, status validating → awaiting_approval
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
    API->>DB: approved_spec_version = 1, status provisioning
    API-->>FE: 200
    loop every 2 s while active
        FE->>API: GET /events?after=n
        API-->>FE: new events
        FE->>API: GET /campaigns/{id} (and /experiments when evidence arrives)
        FE->>U: update status, charts, budget
    end
    CO->>DB: … iterations … status completed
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
    Note over DB: Coordinator writes the partial final report, status stopped
    FE->>API: GET /events (polling)
    API-->>FE: campaign.stopped
    FE->>U: red eyes, partial results
```

## 5. UI behavior rules

1. The Stop button is visible in every active status and asks for confirmation. After a stop is requested, the UI shows "Stopping…" until the `campaign.stopped` event arrives.
2. Approve always sends the `spec_version` shown on screen. A `409 STALE_SPEC_VERSION` reloads the plan.
3. Values from the user's JSON are marked "from you" on the Test plan screen; values the agent filled in are marked "assumed" and listed under assumptions.
4. Stopped and failed campaigns still get a final report with the evidence gathered so far.
5. Hypotheses are always labeled "unverified". Findings link to the experiments they cite.
6. The three evidence outcomes are shown separately: the run executed, the measurement is valid, the SLO passed.
7. Users see only their own campaigns; an admin view lists all of them.
