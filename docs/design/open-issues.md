# Open Issues

Problems found while merging the team's design document (2026-10-12), the workflow diagram (2026-10-13), and the earlier workflow PDF into these documents. For each one: the problem, a recommendation, and what the documents assume until the team decides. Sections 1 to 16 need a team decision. The table after them (17 to 27) lists gaps the documents fill in, which the owners should confirm. The last section lists small fixes.

## Needs a team decision

### 1. ENDPOINT targets

**Update (2026-10-14, Remi).** `endpoint` targets are supported for the local milestone: the Request Validator authorizes them (only the team's sample service in MVP1) and probes reachability, and the coordinator skips provisioning for them.

**Resolved by the diagram.** The campaign request is "intent + Docker image + constraints", so only `IMAGE` targets are in scope. `ENDPOINT` and `REPOSITORY` remain in the enum for later and are answered `UNSUPPORTED`. If `ENDPOINT` is added later, it should be limited to an administrator allow-list, because load-testing arbitrary URLs bypasses isolation and could hit third parties.

### 2. Agent framework: ADK vs OpenAI Agents SDK

**Note (2026-10-16).** The first implemented agents call Gemini directly through `google-genai` (one model call each) and can be wrapped in ADK later.

**Resolved (2026-10-13).** ATLAS uses Gemini on Vertex AI only, with no OpenAI. The team has $300 of GCP credits per member. Agents are built with Google ADK. The planning pseudocode's Agents SDK-style calls (`Agent`, `Runner.run`, `final_output_as`) map one-to-one onto ADK ([agents.md §2](agents.md#2-agent-package-layout)), and "Agent Framework: Gemini" in the team document should read "Google ADK with Gemini".

### 3. Who validates and authorizes manifests

**Resolved (2026-10-15, Akul):** manifest validation is the Provisioning Worker's `authorize(context, proposal)` method. The coordinator calls it before `deploy`.

**Local milestone implementation (2026-10-15):** the existing Provisioning Worker independently validates Compose proposals against coordinator context and local per-deployment resource caps through `authorize`. No separate component is added. Shared aggregate reservations and production authorization remain open. See [local provisioning](lld/provisioning.md).

**Problem.** The diagram says manifest validation is required before deployment and that its owner is still TBD. The team design document also leaves open how the approval is passed to the worker.

**Recommendation.** A deterministic step that:
- checks the manifests against the Coordinator's `ProvisioningContext` (image, resources, namespace, names) and the platform policy;
- reserves the service's CPU and memory (issue 12);
- issues `AuthorizedProvisioning`: the exact bundle in GCS, its hash, and the authorization.

The worker accepts nothing else. Proposed owner: Yuanke, since authorization and reservations already live in the Policy Validator. It would reuse Akul's `check_manifests`.

**Assumed:** the contract in [contracts.md §8](contracts.md#8-provisioning-contractsprovisioningpy-owner-akul); owner TBD.

### 4. Provisioning Agent asking questions mid-campaign

**Resolved (2026-10-15).** The Request Understanding Agent asks for the port before the request is accepted, and the Provisioning Agent returns only `PROPOSE` or `FAILED` (no `INCOMPLETE`).

**Problem.** The Provisioning Agent can return `INCOMPLETE` ("Which TCP port…?") after the user has approved the campaign, while branch B is running. Pausing a running campaign to ask the user is awkward and holds reserved resources.

**Recommendation.** Resolve the port earlier. The Request Understanding Agent uses `inspect_image_metadata` (or asks the user), and the Request Validator rejects specs without a port (`PORT_UNKNOWN`). A mid-campaign `INCOMPLETE` is then treated as a failed run.

**Assumed:** as recommended.

### 5. Infrastructure tools for agents

**Problem.** The team's tool diagram gives agents "Cloud APIs, Terraform, Kubernetes". Write access would contradict the rule that privileged operations go through the Coordinator and the Harness, and the PDF's "read-only / side-effect-free tools". Terraform is also not in our stack: the course and our deployment use Pulumi.

**Recommendation.** Infrastructure tools are read-only inspection only: `inspect_image_metadata` and `get_cluster_capacity`. Drop Terraform.

**Assumed:** as recommended.

### 6. Executor needs the target endpoint

**Problem.** The executor's `submit(plan, idempotency_key)` has no way to receive the deployed service's endpoint. The diagram feeds both the authorized experiment and the `READY` endpoint into the Coordinator's join, then into the Executor.

**Recommendation.** `submit(plan, target_endpoint, idempotency_key)`; the Coordinator passes the endpoint from the round's `READY` deployment.

**Assumed:** as recommended.

### 7. RAG: optional or core

**Resolved (2026-10-13): optional for now**, as in the team diagram. Agents work without it. The knowledge-retrieval tool, the ChromaDB container and the ingestion command stay in the design behind a setting (`RAG_ENABLED=false` by default), so they can be switched on later without changing contracts. Akul keeps ownership for when it is enabled.

### 8. Development runtime: Docker or Kubernetes

**Local milestone decision (2026-10-15, Akul):** use Docker Compose for laptop deployment; Kubernetes/cloud deployment is deferred. The [provisioning design](lld/provisioning.md) supersedes the recommendation below for this milestone.

**Problem.** The team designs provisioning around Kubernetes manifests and a Kubernetes client. Our earlier plan used plain Docker for MS2 and GKE from MS3, which would need two provisioning and execution backends.

**Recommendation.** Use Kubernetes everywhere: a local `kind` cluster for development and CI, and GKE in the cloud ([D8](decisions.md#d8-docker-compose-for-the-local-milestone-kubernetes-later)).

**Assumed:** as recommended.

### 9. Planner STOP vs Stop Evaluator

**Problem.** The planner can return `STOP: OBJECTIVE_REACHED`, while the workflow PDF gives the stop decision to the deterministic Coordinator Stop Evaluator. A model claiming success is not proof.

**Recommendation.** The planner's `STOP` is advisory. For capacity objectives, `OBJECTIVE_REACHED` is accepted only if the deterministic precision rule also holds; otherwise the report says the precision target was not reached.

**Assumed:** as recommended ([workflow.md §5](workflow.md#6-stop-rules-step-13)).

### 10. Idle deployments while branch A waits

**Problem.** Branch B may finish long before branch A, for example when the Policy Validator defers the experiment because capacity is busy, or replans several times. The ready deployment then holds CPU and memory while nothing runs.

**Recommendation.** Keep it for a short time (the configuration does not depend on the plan, so a replan does not need a new deployment). The Supervisor cleans it up after `max_idle_deployment_seconds` (for example 300), and branch B re-provisions once A is authorized.

**Assumed:** as recommended.

### 11. User approval is not in the diagram

**Problem.** The diagram goes from the Request Validator straight to "start parallel work". The user approval step confirmed on 2026-10-11, and the clarification loop, are not drawn.

**Recommendation.** Keep both. Approval is the point where the user accepts the limits before any load is sent, and the SOW promises it. Clarification comes from the team's Request Understanding design. If the team wants to drop approval, the validated limits act as consent and `AWAITING_APPROVAL` disappears.

**Assumed:** approval kept.

### 12. Resource admission for the parallel provisioning branch

**Partly addressed (2026-10-15).** The worker enforces per-deployment CPU and memory caps locally; shared, platform-wide reservations remain open.

**Problem.** In the diagram, the Policy Validator authorizes the *experiment* in branch A, while branch B deploys the service in parallel. Nothing in branch B admits the service's CPU and memory against platform capacity, so a busy platform could be over-committed.

**Recommendation.** Manifest validation (issue 3) reserves the service's resources atomically before the worker applies anything, and the Policy Validator reserves the experiment's runtime, generator and run slot. Both reservations are released at cleanup.

**Assumed:** as recommended ([database.md §3](database.md#3-key-rules)).

### 13. `ProvisioningContext` has no experiment yet

**Resolved (2026-10-15, Akul):** `ProvisioningContext` is `campaign_id`, `deployment_id`, the accepted `CampaignSpec` and `ServiceResources`; no experiment is needed.

**Problem.** The team's `ProvisioningContext` contains `experiment: Experiment`, but in the parallel flow the experiment does not exist yet when branch B starts. The same holds for `ProvisioningWorkerResult.experiment_id`.

**Recommendation.** Replace `experiment` with the round's `iteration`, a `deployment_id`, the image and the current service configuration. `experiment_id` in the worker result stays empty.

**Assumed:** as recommended ([contracts.md §8](contracts.md#8-provisioning-contractsprovisioningpy-owner-akul)).

### 14. The planner cannot choose CPU and memory for the current round

**Update (2026-10-16).** `CampaignSpec` carries no CPU or memory; the coordinator supplies `ServiceResources` (default 0.5 CPU, 256 MiB). The planner's `service_change` (draft) still applies from the next round.

**Problem.** "CPU/memory configuration must be available to provisioning independently of the current planning run" means the planner cannot pick the configuration of the experiment it is designing. This matters for diagnosis and configuration comparisons ("same load at 1 and 2 CPUs").

**Recommendation.** The configuration comes from the campaign: the user's values, or defaults set at validation. The planner may request `service_change` for unset fields; after policy approval it applies from the **next** round, and its evidence records the configuration actually deployed.

**Assumed:** as recommended ([workflow.md §3](workflow.md#3-service-configuration)).

### 15. Readiness acceptance by the Request Validator

**Problem.** An earlier coordinator draft had the Request Validator accept readiness after provisioning. The diagram shows the Request Validator only before planning (schema, scope, authorization), and the worker itself waits for readiness.

**Recommendation.** Drop the separate step. The worker's readiness wait (Kubernetes readiness probe on the health path) is enough, and the Executor checks again that the endpoint is the round's `READY` deployment.

**Assumed:** dropped.

### 16. Wasted provisioning when planning stops

**Problem.** Because branch B starts with branch A, a round in which the planner returns `STOP` or `FAILED` still pays for a deployment.

**Recommendation.** Accept the cost (one short-lived deployment per campaign at most), and cancel branch B as soon as branch A stops.

**Assumed:** as recommended.

## Gaps filled in the documents (owners please confirm)

| # | Gap in the team document | What the documents add | Owner to confirm |
|---|---|---|---|
| 17 | `CampaignSpec` has no request mix, so k6 cannot know which paths, methods and bodies to send | `Workload` with `EndpointSpec`s | Jiaqing (Remi) |
| 18 | `ExperimentSpec` is empty | `load` (k6 profile), `hypothesis`, optional `service_change` for later rounds | Lareina (Jiayu) |
| 19 | `SLO`, `Money`, `EnvironmentConstraints`, `Budget` and `ResourceUsage` are referenced but undefined; `Metric` only allows p90, p95 and p99, so error rate and throughput cannot be expressed | Definitions in [contracts.md §2–3](contracts.md#2-utility-types-contractscommonpy); `Metric` gains `name` and `unit` | Jiaqing, Yuanke |
| 20 | Where to put the SLO outcome is TBD; execution status is missing from evidence | `ExperimentEvidence.execution_status` and `slo_results`, kept separate from `quality` | Yuanke |
| 21 | `PlanningResult.type` lists `PROPOSE \| STOP` but defines `FAILED`; the planner–critic loop has no revision limit (it could loop forever) | `FAILED` added to the type; `MAX_REVISIONS = 2` | Lareina (Jiayu) |
| 22 | `AuthorizedPlan` lists `experiment_id` twice; `ExecutionAuthorization` is undefined; who builds `AuthorizedPlan` is TBD | Defined; the Policy Validator builds it on approval, with a new `run_id` | Yuanke |
| 23 | Policy input "resource availability / reservation details: TBD"; current concurrency source TBD | `ResourceAvailability` computed from open reservations; atomic reservation with an expiry | Yuanke, Saumya |
| 24 | `RequestDraft` is loaded and saved but its home is unclear (an agent writing to the database would break the stateless-agent rule) | The Coordinator loads and saves it (plain code), `request_drafts` table | Jiaqing, Saumya |
| 25 | `CampaignState.status` (ACTIVE, FINISHED, FAILED, CANCELLED) is too coarse to drive the workflow | Kept as the user-facing status, with an added `phase` for the Coordinator | Saumya |
| 26 | User-specified service configuration had no place in the spec | `CampaignTarget.service`; user values are fixed; defaults fill the rest (`current_service`); per-customer contracts are out of scope | Jiaqing, Lareina |
| 27 | The round's two parallel branches need saved state for restarts | `RoundState` and the `rounds` table | Saumya |

## 28. Small fixes

- Job split names: the team document says "Remi" for the Request Understanding and Validator owner. These documents assume that is Jiaqing Dai and write "Jiaqing (Remi)". Please confirm.
- The job split in the team document should also note that every member builds the API endpoints and UI for their own components (and RAG, if enabled, with Akul).
- "MVP1 scope" in the Request Understanding workflow: the team agreed on milestones rather than MVPs, so this should read "current scope (MS2: IMAGE targets)".
- Typos: Experiemnt, Plannig, taregets, provisining, Provisoning, CANCLED, aysnc, intput.
- `Quality.PARTIAL` needs a definition; the documents propose minor drops or an achieved rate of 90–95 % of offered ([execution.md §4](execution.md#4-result-processing-step-11-yuanke)).
- `PlanningContext` is the whole `Campaign` with its history. For long campaigns, the history passed to the planner should be summarized (latest N experiments plus per-level aggregates), with details available through `query_experiment_evidence`.


## 29. Four-container runtime integration (2026-10-13)

The requested starter layout separates frontend, agents, harness and coordinator. See [code-structure.md](code-structure.md). This supersedes the former single-backend-image source layout; the scaffold does not implement deployment or settle the contracts above.

- The public API lives in the coordinator container; internal agent/harness APIs and coordinator clients still need their routes, timeouts, idempotency and operation lifecycle agreed.
- Confirm the integration owners for the agents and harness API bootstraps, in addition to each component's owner.
- Decide where the independent Supervisor runs without silently adding a fifth application container or losing cleanup when the coordinator is unavailable.
- Keep manifest validation/resource admission in the existing component set; assignment is still open (#3/#12). The scaffold does not add a separate DeploymentValidator package.
- Add per-service packaging, locks, Dockerfiles and Compose wiring before using the old development commands.

## 30. Coordinator integration with the request and provisioning components (2026-10-16)

The coordinator now uses the shared contracts for request understanding, validation and provisioning. Points for the owners:

- **Precision for capacity campaigns.** `CampaignSpec` has no precision field, so the stop rule uses the coordinator setting `ATLAS_CAPACITY_PRECISION` (default 10 %). Add it to the spec if users should choose it (Remi).
- **HTTP routes.** The components expose Python methods; the coordinator proposes the internal routes in [api.md](api.md#internal-service-apis-draft). The service bootstraps (agents-service, harness-service) need to expose them, mapping a rejected `authorize` (ValueError) to HTTP 422.
- **Long `deploy`.** `ProvisioningWorker.deploy` waits for readiness before returning; over HTTP the coordinator allows 150 s and then polls `get_status`. A `202` + polling route would avoid holding the connection (Akul).
- **Total budget across linked campaigns.** Each linked campaign enforces its own `max_cost_usd`; the shared `total_budget_usd` is checked only at validation.
- **BLOCKED requests.** The coordinator rebuilds a `RequestDraft` from the user's values (defaults are dropped) so the agent can apply the user's fix in the next round (Remi to confirm this is the intended use).

## 31. Rules planner repeats the same load after PARTIAL results (2026-10-20)

**Status:** Open. The response to repeated PARTIAL runs needs agreement.

**Implementation area:** Experiment Planning, owned by Lareina. The affected backend is `RuleBasedPlanningBackend` in [runtime/rules.py](../../src/agents-service/atlas_agents/runtime/rules.py). This is a planning-strategy issue, not a missing Analysis-to-Planner interface.

**Observed.** In campaign `398f22ec-7383-48a8-8eb7-55828d8e9580`, with rules planning and Gemini analysis enabled, 100 offered RPS produced VALID evidence and passed the SLOs. At 200 offered RPS, only about 112 RPS was achieved, so the Processor marked the evidence PARTIAL. Analysis compared the runs and recommended trying 125 RPS. Its findings and recommendations were saved in planning history, but the planner continued proposing 200 RPS until the campaign exhausted its budget.

**Current behavior.** The rules planner derives capacity bounds only from VALID evidence with known SLO outcomes. It does not use the text recommendations. With a passing observation at 100 RPS and no qualifying upper bound, its doubling strategy keeps selecting 200 RPS. PARTIAL is already supported by the shared history schema; no new status or feedback transport is needed.

**Proposed handling in Planner.** Track repeated PARTIAL outcomes at the same load and comparable configuration. After a bounded number of attempts, choose an alternative feasible load or return a supported STOP result with an explanation. The retry limit, alternative-load strategy, and stop reason remain to be agreed. The rules backend should implement an explicit policy rather than parse free-form model recommendations.

**Evidence boundary.** Failure to deliver 200 RPS does not establish a service-capacity upper bound: the load generator may be the limitation. Keep the Processor's PARTIAL classification and do not silently convert it into a numerical failure bound. Analysis recommendations remain advisory; the Coordinator retains final stop/continue decisions.

**Verification for the fix.** Add planner tests with a VALID passing 100-RPS run followed by repeated PARTIAL 200-RPS runs. Check that retries are bounded, subsequent proposals obey campaign limits, and no unsupported capacity upper bound or objective-reached claim is introduced. Repeat an E2E campaign to confirm it no longer spends all remaining experiments on the unchanged load.

