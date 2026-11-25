# User flows: checking a journey across API calls

A **user flow** campaign (objective `flow_verification`) checks that a user journey can be completed end to end. For example, a grocery app's journey is log in → browse → search → add to cart → check out. A capacity campaign asks how much load one request can take; a flow asks whether the journey works, and if not, at which step it breaks.

## What the user defines

New Test → Describe → **User flow** opens a step-by-step form (`src/frontend/src/panels/flow/`):

| Part | Contents |
|---|---|
| **Inputs** | Named values for the steps, such as a test username. An input marked **secret** is masked in every API response and report, never sent to a model, and reaches k6 only as an environment variable |
| **Steps** (1 to 10) | Method, path, headers and JSON body, where `{{name}}` is replaced by an input, a saved value or a built-in variable. **Expect**: status (default any 2xx), response checks on a JSON path (`exists`, `not_empty`, `equals`, `contains`) and an optional latency limit. **Save from response**: `variable ← $.json.path`, for later steps |
| **Run size** | Simulated users (1–1,000), journeys per user (1–1,000), pass threshold (50–100% of journeys must complete), maximum duration (10–1,800 s) |

**Built-in variables**, set for every journey:
- `{{$id}}`: an integer unique to the journey within the run. It is spread across runs by a run-specific base, so the same ids are unlikely to come back in another run.
- `{{$uuid}}`: a random UUID.
- `{{$user}}`: the simulated user's number, from 1 to the number of users.
- `{{$journey}}`: the journey's number for that user.

Use `{{$id}}` wherever the service expects the client to choose an id; otherwise concurrent users share records and interfere with each other. Inputs and saved values cannot start with `$`.

The form checks the flow as you type: a variable used before it is saved, invalid JSON, a path that is not relative, and out-of-range run sizes. **Load QuickPizza example** fills in a four-step journey: log in, get a recommendation, rate it, see the rating.

Contract: `UserFlow` in `shared/contracts/atlas_contracts/campaign.py`. The structural rules are in `atlas_contracts/flow.py`, which the Request Validator, the k6 renderer and the coordinator's API views share.

## How it runs

```mermaid
sequenceDiagram
    actor U as User
    participant C as Coordinator
    participant RU as Request Understanding
    participant RV as Request Validator
    participant P as Policy Validator
    participant W as Provisioning Worker
    participant X as Executor (k6)
    participant R as Result Processor

    U->>C: POST /campaigns (target + flow, objective flow_verification)
    C->>RU: CampaignRequest (no description: the flow is never sent to a model)
    RU-->>C: RESOLVED spec with the flow
    C->>RV: validate (flow structure, users ≤ max_concurrency, duration, budget for one run)
    RV-->>C: ACCEPTED
    U->>C: approve
    Note over C: No planning agent: one fixed experiment,<br/>per-vu-iterations, users × journeys
    C->>P: policy decision (run size must match the user's)
    P-->>C: APPROVED
    C->>W: deploy the target (or register an allowlisted endpoint)
    C->>X: run the flow script (secret inputs as an environment variable)
    X-->>C: SUCCEEDED, k6 metrics
    C->>R: process evidence
    R-->>C: flow result: completed / journeys, verdict, per-step ok/failed, failure reasons and samples
    Note over C: Stop: OBJECTIVE_REACHED after one run;<br/>the verdict (PASS / FAIL) is the result
    C-->>U: report.flow, Results timeline
```

- **Script** (`atlas_harness/executor/k6/flow_script.py`): k6 `per-vu-iterations`. k6 does not record request URLs or error messages (`systemTags` leaves out `url` and `error`), because a filled-in path can contain a secret; each request is named by its path template instead. Each user runs the journey `journeys_per_user` times, as fast as the service answers. A journey stops at its first failed step. Per-step outcomes are k6 custom metrics: `flow_journeys`, `flow_journeys_completed`, `flow_step_ok`, and `flow_step_fail` (tagged with the reason and, for each user's first failures, a 200-character response sample with secrets and token-like values masked), plus `flow_step_duration`. Redirects are not followed.
- **Evidence** (`atlas_harness/result_processor/k6.py`, `flow_evidence`) includes:
  - completion rate against the threshold, giving the verdict;
  - per-step ok and failed counts, with p50 and p95 latency;
  - the top failure reasons, each with a sample response;
  - a one-line summary, such as "The journey breaks at step 4 (See my ratings): HTTP 401 (expected 200) in 12 journey(s)."

  If fewer journeys ran than planned before the time limit, the evidence is PARTIAL. If no journeys ran, it is INVALID.
- **Analysis**: the summary is recorded as the finding; the analysis model is not called, because the flow evidence already names the failing step.

## Safety

- **Same targets as other campaigns:** a flow runs only against a deployment ATLAS created, or an allowlisted running endpoint. Steps use relative paths, so a flow cannot reach another host.
- **Steps that change data** (POST, PUT, PATCH, DELETE) are marked "changes data" in the plan, together with a warning to use a test deployment.
- **Approval:** the run size is shown with its total number of journeys before approval, and the Policy Validator refuses any other size.
- **Secrets:**
  - Where they are kept out: API responses (masked recursively wherever a spec appears), reports, model prompts (the flow is removed from the Request Understanding prompt and carried over from the draft), the stored k6 script, and k6's raw metrics and logs (no URL or error tags).
  - Where they are still stored: the coordinator's database and the harness's internal run records (`record.json`), like the rest of the campaign.

## Limits (MS4)

- Steps run in a fixed order, with no branching or loops.
- JSON paths are a small subset: `$.a.b[0].c`.
- Response bodies are read as text and parsed as JSON only when a step has checks or saved values.
- A flow is one fixed run: there is no search over load. Running flows under increasing load (journeys per second) is the planned next phase.
- Flows are written by hand; generating them from a description or an OpenAPI document is a later phase.
