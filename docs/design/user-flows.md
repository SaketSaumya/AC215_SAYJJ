# User flows: checking a journey across API calls

A **user flow** campaign (objective `flow_verification`) checks that a user journey can be completed end to end. For example, a grocery app's journey is log in → browse → search → add to cart → check out. A capacity campaign asks how much load one request can take; a flow asks whether the journey works, and if not, at which step it breaks.

## What the user defines

New Test → Describe → **User flow** opens a step-by-step form (`src/frontend/src/panels/flow/`), which the user fills in by hand (**I'll write the steps**) or ATLAS drafts from a description and the API document ([below](#atlas-drafts-the-flow)):

| Part | Contents |
|---|---|
| **Inputs** | Named values for the steps, such as a test username. An input marked **secret** is masked in every API response and report, never sent to a model, and reaches k6 only as an environment variable |
| **Steps** (1 to 10) | Method, path, headers and JSON body, where `{{name}}` is replaced by an input, a saved value or a built-in variable. **Expect**: status (default any 2xx), response checks on a JSON path (`exists`, `not_empty`, `equals`, `contains`; the value may use `{{name}}` too, such as `$.petId equals {{pet_id}}`) and an optional latency limit. **Save from response**: `variable ← $.json.path`, for later steps |
| **Run size** | Simulated users (1–1,000), journeys per user (1–1,000), pass threshold (50–100% of journeys must complete), maximum duration (10–1,800 s) |

**Built-in variables**, set for every journey:
- `{{$id}}`: an integer unique to the journey within the run. It is spread across runs by a run-specific base, so the same ids are unlikely to come back in another run.
- `{{$uuid}}`: a random UUID.
- `{{$user}}`: the simulated user's number, from 1 to the number of users.
- `{{$journey}}`: the journey's number for that user.

Use `{{$id}}` wherever the service expects the client to choose an id; otherwise concurrent users share records and interfere with each other. Inputs and saved values cannot start with `$`.

The form checks the flow as you type: a variable used before it is saved, invalid JSON, a path that is not relative, and out-of-range run sizes. **Load QuickPizza example** fills in a four-step journey: log in, get a recommendation, rate it, see the rating.

## ATLAS drafts the flow

**Let ATLAS draft it** (the default) fills the same form from two things the user gives:

- **The journey in words**, such as "log in, search for basil, add the first result to the cart, check out".
- **The service's API document**, uploaded as a file (required). An OpenAPI 3 or Swagger 2 document, in JSON or YAML, is condensed to one block per operation: parameters, request body, success response and security. The server's path prefix (`servers[0].url` or `basePath`) is applied to every path. Any other text, such as a Markdown API reference, is sent as it is. Either form is cut at 60,000 characters.

The **Flow Drafting agent** (`src/agents-service/atlas_agents/flow_drafting/`) makes one Gemini call and checks the reply in code:
- it must be a valid `UserFlow`;
- it must follow the shared flow rules (`flow_problems`);
- for an OpenAPI document, every step must call a documented operation.

If a check fails, the problems are sent back once for a corrected reply. A path that is still undocumented after that is returned but flagged in the notes. The draft fills the form with a note on each step (the operation it calls and what it assumed) and up to five notes to check. **Undo the last draft** restores the previous form.

```mermaid
sequenceDiagram
    actor U as User
    participant F as Frontend
    participant C as Coordinator
    participant D as Flow Drafting agent
    participant G as Gemini

    U->>F: journey description + API document
    F->>C: POST /api/v1/flows/draft (input names only)
    C->>D: FlowDraftRequest
    D->>G: rules + condensed document + description
    G-->>D: flow JSON
    Note over D: checks: UserFlow, flow rules, documented paths<br/>(one corrected retry)
    D-->>C: FlowDraftResult (flow, step notes, notes)
    C-->>F: draft
    F-->>U: the step-by-step form, to review and edit
    U->>F: Try it once
    F->>C: flow campaign, 1 user × 1 journey, approved by the click
    C-->>F: flow result
    opt a step failed
        U->>F: Ask ATLAS to fix step N
        F->>C: POST /api/v1/flows/draft (+ the tried flow with input values blank, the failure)
        C->>D: repair
        D-->>F: corrected flow, notes on what changed
    end
```

- **Try it once** creates a flow campaign of 1 user × 1 journey (60 s at most) through the usual path: Request Validator, policy, deployment, run, report. Clicking the button is the approval for that run, so the panel approves the campaign once it is validated. The trial appears in History as "Trial · *flow name*". A trial is marked out of date once the flow changes.
- **Ask ATLAS to fix step N** sends the failing step's index, its failure reason and the response sample (200 characters, credentials masked by the run and again before the prompt; see How it runs), together with the tried flow. The corrected flow replaces the form, with notes on what changed; the user reviews it and tries again.
- **Credentials:** the draft adds an input for each value the user must supply, such as a username and password, with secret set for passwords, tokens and keys. Their values are blank; the user fills them in, and the trial cannot start until every input has a value.
- **The run size stays the user's:** a draft or a repair never changes users, journeys, threshold or duration.

What the model sees, and what it never sees:

| Sent to the model | Never sent |
|---|---|
| The description, the condensed document, input names and secret flags | Input values: the frontend sends names only, the coordinator blanks any value in a repair's flow, and the contract (`FlowDraftRequest`) refuses a flow with values |
| For a repair: the tried flow (no values), the failure reason and the masked sample | The run size |

Before a draft or a repair, the frontend refuses to send text that contains a secret input's value: the description, the document, or a step that has the value typed in instead of `{{name}}`. The description, document and sample sit between tags the prompt names as data, and those tags are stripped from the text itself. Whatever the model returns is still reviewed by the user, checked by the Request Validator and approved before the real run.

Without a Gemini key, drafting answers that the model is not configured, and **I'll write the steps** still works.

Contract: `atlas_contracts/flow_draft.py` (`FlowDraftRequest` → `FlowDraftResult`). Routes: `POST /api/v1/flows/draft` (coordinator, creates nothing) and `POST /internal/v1/flow-drafting` (agents-service).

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

- **Script** (`atlas_harness/executor/k6/flow_script.py`): k6 `per-vu-iterations`. k6 does not record request URLs or error messages (`systemTags` leaves out `url` and `error`), because a filled-in path can contain a secret; each request is named by its path template instead. Each user runs the journey `journeys_per_user` times, as fast as the service answers. A journey stops at its first failed step. Per-step outcomes are k6 custom metrics: `flow_journeys`, `flow_journeys_completed`, `flow_step_ok`, and `flow_step_fail` (tagged with the reason and, for each user's first failures, a 200-character response sample), plus `flow_step_duration`. A sample is masked before it is cut to length and stored, whether or not the journey got far enough to save a credential: JSON fields with a sensitive name (`token`, `password`, `session`, …), JWT and Bearer/Basic values, and the values of secret inputs and sensitive saved variables as sent, JSON-escaped and URL-encoded. If a secret is too short to mask safely (under 3 characters), the step has no sample. The Flow Drafting agent masks token-shaped values again before a sample enters a repair prompt. Redirects are not followed.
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
- Drafting needs an uploaded API document: ATLAS does not discover a service's API on its own.
- A trial deploys the target each time (5–25 s before the journey runs).
