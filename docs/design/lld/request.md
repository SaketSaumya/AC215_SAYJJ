# Request Understanding & Validation — Low-Level Design

## Overview

These two components are the entry point of ATLAS: they turn a raw user request into one or more validated `CampaignSpec`s that every downstream component reads. Both are invoked only by the Coordinator and never call other components directly.

| Component | Type | Responsibility | Does not |
| --- | --- | --- | --- |
| Request Understanding Agent | Agent (LLM) + plain code | Interprets natural-language intent plus optional partial JSON and produces one `CampaignSpec` per campaign, or asks for clarification, or declines | Validate, authorize, store anything, or invent values the user did not give |
| Request Validator | Harness (deterministic) | Checks the specs for schema, scope, constraint consistency, budget, authorization and endpoint reachability | Interpret language or fill in missing fields |

Three rules drive the design. Structured input wins over natural language when they conflict. The agent never guesses a value the user did not state: it either applies a documented platform default (and marks it as a default) or reports the field as missing. The LLM only extracts; every decision (merging, required fields, questions, defaults) is plain code.

**Several campaigns per request.** One request can ask for several campaigns, e.g. "test at 10 RPS and 100 RPS, and also find max capacity with p99 under 200 ms". They share one target and one total budget and differ only in what the user asks for: `objective`, `slo` and `workload` (including `target_rps`, method and path). CPU and memory are not in the spec: provisioning uses platform defaults, and users cannot configure them in MS2.

## Inputs and outputs at a glance

| Component | Input | Comes from | Output | Goes to |
| --- | --- | --- | --- | --- |
| Request Understanding Agent | `CampaignRequest`: the user's text and/or partial JSON, plus the saved draft | Coordinator | `RequestUnderstandingResult`: status, plus `specs` and `total_budget_usd` when RESOLVED, or questions and an updated draft when INCOMPLETE | Coordinator |
| Request Validator | `specs`, `total_budget_usd`, `user_id` | Coordinator | `CampaignValidationResult`: status and issues, plus the validated `specs` when ACCEPTED | Coordinator |

Neither component writes to the database. The Coordinator stores the clarification draft between rounds and the accepted specs (see *Clarification and drafts*).

## Data schemas

The models live in `shared/contracts/atlas_contracts/` (`campaign.py`, `request.py`).

### CampaignRequest (input from Coordinator)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| request\_id | str | yes | Assigned by Coordinator, one per round |
| user\_id | str | yes | Who sent the request. Set by the platform after login, never by the LLM. Used for the authorization check |
| session\_id | str | yes | Assigned by Coordinator. Identifies one conversation: stays the same across clarification rounds; key of the draft. It is not a campaign id: one request can become several campaigns, and the Coordinator assigns each its own `campaign_id` |
| intent | str | one of intent / spec | Natural-language goal, or the user's answer to a clarification question |
| spec | partial JSON, shaped like the draft | one of intent / spec | Structured input from the user; wins on conflict |
| draft | RequestDraft or null | no | Loaded by the Coordinator; null in the first round |
| upload | {kind: image\_tar / dockerfile\_zip, path} or null | no | Set only by the Coordinator after it stores the user's uploaded file. The only source of `target.upload`: one in `spec` (user input) or from the LLM is dropped |

There is no `history` field: earlier rounds are summarised in the draft instead of being resent.

### RequestUnderstandingResult (agent output)

| Field | Type | Description |
| --- | --- | --- |
| request\_id | str | Echoed from input |
| status | RESOLVED / INCOMPLETE / UNSUPPORTED | Outcome |
| specs | list of CampaignSpec | When RESOLVED, at least one; all share the same target |
| total\_budget\_usd | number | When RESOLVED; shared by all specs |
| field\_sources | map path to user / default | Where each value came from, e.g. `target.port`, `specs[1].slo.p99_latency_ms`, `total_budget_usd` |
| missing\_fields | list of str | When INCOMPLETE |
| clarification\_questions | list of str | When INCOMPLETE, shown to the user |
| reason | str or null | When UNSUPPORTED |
| draft | RequestDraft or null | When INCOMPLETE; the Coordinator saves it |

`inferred` exists in the enum but is not used in the first version.

### CampaignSpec (shared, consumed downstream)

| Block | Field | Type | Description | Main consumer |
| --- | --- | --- | --- | --- |
| target | type | endpoint / docker\_image | MVP1 types; git\_repo is UNSUPPORTED until MVP2 | Provisioning, Executor |
|  | url | str | Base URL, for endpoint | Executor |
|  | upload | {kind: image\_tar / dockerfile\_zip, path} | For docker\_image: the file the user uploaded (a `docker save` tar, or a zip with a Dockerfile and the source). Comes only from `CampaignRequest.upload` (or the draft, for an earlier round) | Request Validator, Provisioning |
|  | image, port, health\_path, env | str, int, str, map | For docker\_image: an image name (needed if there is no upload), port (required), health\_path and env (to confirm with Akul) | Provisioning |
| objective | type | performance\_characterization / capacity\_estimation / bottleneck\_diagnosis | What the campaign answers | Planning |
| slo | p95\_latency\_ms, p99\_latency\_ms, max\_error\_rate | number | Pass criteria; at least one required for capacity\_estimation | Planning, Result Processor |
| workload | method, path, headers, body | str, str, map, json | The request the load generator sends | Planning, Executor |
|  | target\_rps | int or null | Fixed load; required for performance\_characterization | Planning |
| constraints.budget | max\_experiments, max\_total\_runtime\_sec, max\_cost\_usd | int, int, number | This campaign's budget | Policy Validator, Stop Evaluator |
| constraints.execution | max\_rps, max\_concurrency, max\_experiment\_duration\_sec | int | Per-experiment limits | Policy Validator |
| notes | — | str | Context from the intent that has no field (e.g. a suspected bottleneck) | Planning, Analysis |

One `CampaignSpec` is one campaign. It always carries a concrete `max_cost_usd`: the user may leave the budget out, but the agent then fills a default, so the budget guardrail always applies.

### CampaignValidationResult (validator output)

| Field | Type | Description |
| --- | --- | --- |
| request\_id | str | Echoed from input |
| status | ACCEPTED / BLOCKED / REJECTED | BLOCKED = fixable by the user; REJECTED = cannot proceed |
| specs | list of CampaignSpec | The validated specs, when ACCEPTED |
| issues | list of {field, code, message} | Every failed check; `field` names the campaign, e.g. `specs[1].slo` |

## Workflow

```mermaid
flowchart LR
    U(["User request"]) --> C["Coordinator"]
    C --> A["Request<br/>Understanding Agent"]
    A -->|INCOMPLETE| Q["Save draft, ask user<br/>→ next round"]
    A -->|"RESOLVED<br/>specs + budget"| V["Request<br/>Validator"]
    A -->|UNSUPPORTED| E1["End the request,<br/>tell the user why"]
    V -->|BLOCKED| F["Show the issues<br/>→ user fixes, next round"]
    V -->|ACCEPTED| P["Store the specs,<br/>start Planning<br/>and Provisioning"]
    V -->|REJECTED| E2["End the request,<br/>tell the user why"]
```

Every result returns to the Coordinator, which handles it as the boxes show: INCOMPLETE and BLOCKED go back to the user, and the next message comes back through the Coordinator with the same `session_id` (and the saved draft, for INCOMPLETE); UNSUPPORTED and REJECTED end the request; only ACCEPTED reaches Planning and Provisioning.

Inside the agent, one round is:

1. Read the draft from the request (empty in the first round).
2. If there is text, the LLM reads the draft, the last questions and the new message, and returns the **complete updated state** `{target, specs, total_budget_usd}` with only values the user stated. Then this round's JSON is applied on top. Unknown fields, nulls and blank strings are dropped, and small format slips are fixed (`"get"` → `"GET"`, `"100"` → `100` in number fields, `"api"` → `"/api"`), so the user is not asked again for something they said correctly. `target.upload` comes only from `CampaignRequest.upload` (or the draft, while the target is still a Docker image): one from the model or from the user's own JSON is dropped, so no one can point the validator at an arbitrary file. An upload implies a `docker_image` target. The upload's server path is never sent to the LLM.
3. Code compares the result with the draft: new or changed values are marked `user`, unchanged ones keep their old source. Values marked `default` are dropped and recomputed.
4. A `git_repo` target (the model's answer for a repository link) becomes a `docker_image` target with `git: {url}`; a form's `git` source is kept as given. A `docker_image` target needs one of `image`, `upload` or `git`.
5. Code checks the required fields. Missing → INCOMPLETE with template questions and a new draft (UNSUPPORTED after 3 rounds). Complete → fill defaults, build each `CampaignSpec`, RESOLVED. A value that fails the schema is dropped and asked again with the field's own question, prefixed "That value didn't look right."; internal field names are never shown.

The LLM returns the complete state rather than only the changes, so a correction ("make it p95 instead") simply replaces the old value, and campaigns do not have to be matched up by the model.

### Clarification and drafts

The draft is loaded and saved by the **Coordinator**; the agent receives it in `CampaignRequest.draft` and returns the updated one in the INCOMPLETE result. The agent stays stateless because `agents-service` has no database write access, and a stateless agent gives the same output for the same input, which keeps it easy to test and retry.

| Draft field | Description |
| --- | --- |
| session\_id | Key |
| target | The shared target so far |
| specs | One partial spec per campaign, without target |
| total\_budget\_usd | The user's total budget, if given |
| field\_sources | Where each value came from |
| missing\_fields | Fields still missing |
| questions | Questions asked in the latest round |
| round | Number of clarification rounds so far |

Only the draft and the last questions are sent to the LLM, not the whole conversation. Defaults are never stored in the draft.

Three rules keep this predictable:

- **Precedence:** this round's JSON wins over this round's text, which wins over the draft, so the user can change their mind.
- **The LLM does not change state:** it only sees the draft and the new answer; code decides what is stored.
- **At most 3 rounds of questions:** if the 4th message still leaves fields missing, the agent returns UNSUPPORTED ("please resubmit a complete request").

### Defaults

Applied only when every required field is present, and marked `default` in `field_sources`.

| Field | Default |
| --- | --- |
| total\_budget\_usd | max($5, sum of the campaign budgets the user gave) |
| constraints.budget.max\_cost\_usd | What is left of the total, split evenly over the campaigns without their own budget, rounded down to the cent ($2 / 3 → $0.66) |
| constraints.budget.max\_experiments | min(10, ⌊max\_cost\_usd / (max\_experiment\_duration\_sec × $0.001)⌋); if not even 1 fits, 10, and the validator reports the budget |
| constraints.budget.max\_total\_runtime\_sec | 3600 |
| constraints.execution.max\_experiment\_duration\_sec | 300 |
| constraints.execution.max\_concurrency | 100 |
| constraints.execution.max\_rps | max(1000, target\_rps), so a default never conflicts with the user's load |
| slo.max\_error\_rate | 0.01 |

Cost is charged per second of experiment time: `max_experiments × max_experiment_duration_sec × $0.001`. The agent and the validator both read the rate, `COST_PER_SECOND_USD`, from `atlas_contracts.request`; it moves into `PlatformPolicy` once that is agreed.

### Example: two rounds

**Round 1.** Input: *"Test my image remi/shop:1.0, POST /order, find max capacity with p99 under 300ms"*, no draft.
Output: INCOMPLETE, `missing_fields: ["target.port"]`, question *"Which port does the container listen on?"*, draft with the image, the campaign and `round: 1`.

**Round 2.** Input: *"8080, and make it p95 instead"*, with that draft.
Output: RESOLVED, one spec with `port: 8080`, `slo: {p95_latency_ms: 300, max_error_rate: 0.01}` (p99 replaced), `total_budget_usd: 5`, 10 experiments; 7 fields marked `user`, 8 marked `default`. The validator returns ACCEPTED.

## Validation checks

The validator runs these checks in order and reports every failure, not just the first. One rule decides the result: if the user can fix it, BLOCKED; if it is not allowed, REJECTED.

| Check | Example failure | Result |
| --- | --- | --- |
| Schema | `specs[0].target.port` is not a number; `max_rps` is negative | BLOCKED |
| Campaigns | No campaign; more than 5 campaigns | BLOCKED |
|  | Campaigns test different targets | BLOCKED |
|  | Campaign budgets add up to more than `total_budget_usd` | BLOCKED |
| Scope | `git_repo` target type (use `docker_image` with `git`) | REJECTED |
|  | `target.git.url` on a host that is not on the Git host allowlist (`ATLAS_ALLOWED_GIT_HOSTS`; default `github.com`, `gitlab.com`, `bitbucket.org`, `codeberg.org`, matched exactly, https on port 443). A list, not a check of how the name looks: `127.0.0.1.nip.io` or `svc.cluster.local.` look public but are not | REJECTED |
|  | More than one of `image`, `upload`, `git` | BLOCKED |
|  | `capacity_estimation` without any SLO; `performance_characterization` without `target_rps` | BLOCKED |
| Constraint consistency | `max_experiment_duration_sec` exceeds `max_total_runtime_sec`; `target_rps` above `max_rps`; `target_rps` or a limit above the platform cap (reported on `target_rps`, not on a `max_rps` default copied from it) | BLOCKED |
| Budget feasibility | `max_experiments × max_experiment_duration_sec × $0.001` exceeds the campaign's `max_cost_usd` | BLOCKED |
| Upload | docker\_image with neither an upload nor an image name | BLOCKED |
|  | Uploaded file missing, empty or above the size limit (2 GB, also for the unzipped size); not an uncompressed tar, or a tar without `manifest.json` / `index.json`; a zip without a top-level `Dockerfile` (or one inside a single top folder), or with an absolute or `..` path or a symlink | BLOCKED |
|  | Upload outside `ATLAS_UPLOAD_ROOT` (when set), checked before the file is opened | REJECTED |
| Authorization | Docker image was not uploaded by this user (checked in the database by `user_id`); in MVP1, an endpoint other than our sample service | REJECTED |
| Reachability | Endpoint health check fails | BLOCKED |

The shared target is checked once. If the targets differ, each distinct target is still checked, so an unsupported or unauthorized target is reported in the same round. Cost comparisons allow a tiny float tolerance so that exact budget splits still fit.

Endpoint targets are authorized against the harness's allowlist (`atlas_harness.endpoint_allowlist`), independently of the agent and before any network access. It combines `ATLAS_ALLOWED_ENDPOINTS` (comma-separated origins set with the deployment; the older `ATLAS_SAMPLE_ENDPOINTS` is still read; `http://quickpizza:3333` when unset, nothing when set empty) with origins an administrator adds in Settings → Allowed endpoints (kept in `<runtime_dir>/allowlist/endpoints.json`; `ATLAS_ENDPOINT_ALLOWLIST_EDITABLE=false` turns editing off, as on GKE until sign-in verifies administrators). The list is read on every request, so a misread request can never send load to someone else's service. An endpoint is an origin (scheme, host, port): a path, query or credentials are BLOCKED, and the workload's path is added at run time. The same allowlist is checked again when the harness registers the endpoint for each round and before every k6 run, so removing an origin stops new load against it. Image ownership remains a separate check (a placeholder that allows every image for now). Reachability uses a safe health check, `GET url + health_path` (or `/`), healthy on 2xx/3xx, never the real workload request, and only for endpoint targets: a Docker image is not running yet at this point, so its readiness is checked by the Provisioning Worker after deployment. Per-experiment checks (this run's RPS, remaining budget) stay with the Policy Validator; this validator runs once per request.

## Technology stack

| Choice | Used for | Why |
| --- | --- | --- |
| Python | Both components | Team-wide language; same runtime as the Coordinator |
| Pydantic | All schemas | One definition serves as the contract, the validator's schema check and the agent's final check |
| Gemini via `google-genai` | Request Understanding Agent | One JSON-mode call per round (`GEMINI_MODEL`, default `gemini-3.1-flash-lite`); retries 429/503 twice (2 s, 4 s) and non-JSON output once. Uses `GEMINI_API_KEY` for now; Vertex AI later without code changes |
| Agent framework | Request Understanding Agent | Team chose ADK; this agent needs only one model call, so it calls Gemini directly and can be wrapped in ADK later |
| `urllib` (standard library) | Endpoint health check (`HttpProbe`) | No extra dependency; synchronous with a 3 s timeout. Can move to async httpx later |

## Known limitations and pending items

- A user who restates an old default (e.g. "max RPS 1000") keeps it marked `default`; the value itself is correct.
- If the LLM reorders the campaigns, some sources may be marked `user` instead of `default`.
- If the LLM leaves out a field that was already in the draft, the agent asks for it again (using up a round); it never invents a value to fill the gap.
- The cost rate ($0.001 per second) and the default values are to be confirmed with the team.
- `PlatformLimits` in the validator is to be replaced by the shared `PlatformPolicy` (with Yuanke).
- The image ownership check is a placeholder that always passes.
- Uploads are passed as a local file path, which fits the local Docker Compose milestone; a storage URI or upload id later only changes how the file is opened. The validator checks the file without running it; loading the tar or building the Dockerfile is Provisioning's job (Provisioning currently deploys `target.image`, so an upload without an image name still needs that step). An image name alone is still accepted for now. Uploads must sit under `ATLAS_UPLOAD_ROOT` when it is set (not set: not checked, for local runs); which user an upload belongs to is still a placeholder, like image ownership.
- The endpoint health check is synchronous (standard library, 3 s timeout); it can move to async httpx later. `RequestValidator` defaults to `no_probe` so tests never touch the network; callers pass `HttpProbe()` for real checks.

## Open questions

- [x]  Where are drafts and accepted specs stored? **The Coordinator** stores both; neither component writes to the database.
- [ ]  Does the platform set `user_id` after login?
- [x]  When the user asks for several configurations, who splits the request? **The Request Understanding Agent**: one `CampaignSpec` per campaign, sharing one target and one total budget.
- [x]  How do we estimate the cost of one configuration? **Per second of experiment time**: `max_experiments × max_experiment_duration_sec × $0.001`; the rate is still to be confirmed.
- [ ]  How do we check authorization for endpoint targets after MVP1?
- [ ]  For `docker_image` targets, which fields does the user provide? `port` is required; `health_path` and `env` to confirm with Akul.
- [ ]  Does `CampaignSpec` carry everything Planning needs?
- [x]  Gemini is confirmed. Which agent framework do all agents use? **ADK**; this agent calls Gemini directly for now and can be wrapped later.
