# Local provisioning: high-level design and component contract

Status: implemented for the local milestone, 2026-10-15. Owner: Akul.

## Milestone decision

For the local milestone, deploy the user-provided image with Docker Compose. Kubernetes/cloud deployment is deferred. This supersedes the Kubernetes-only assumption in execution.md and open issue 8 for this milestone. ATLAS platform containers and dynamically provisioned target applications are separate Compose projects. This component does not implement the frontend, coordinator, planner or load generator.

## Responsibilities and flow

```mermaid
flowchart TD
    RV[Request Validator: ACCEPTED] --> C[Coordinator]
    C --> P[Experiment Planning Agent]
    C --> A[Provisioning Agent]
    A -->|ProvisioningResult: Compose proposal| C
    C -->|Original context + proposal| W[Provisioning Worker: validate and authorize]
    W -->|AuthorizedProvisioning| D[Same worker: deploy and wait for readiness]
    D -->|ProvisioningWorkerResult| C
    P -->|Plan through existing policy checks| C
    C -->|Authorized plan + READY endpoint| E[Experiment Executor]
    E --> R[Result Processor]
```

The coordinator owns transitions. The provisioning agent never accesses Docker. Independent deterministic manifest validation is a method of the existing provisioning worker, not another component. The worker compares proposals with the original coordinator context and its own local policy, binds the exact YAML to SHA-256, and rechecks before deployment. This local approval is not a signed authorization or a replacement for future authenticated service transport/global resource admission.

## Minimal inputs and outputs

- `ProvisioningContext`: `campaign_id`, `deployment_id`, accepted `campaign: CampaignSpec`, and `service: ServiceResources`. No experiment id or current planning result is needed. The coordinator assigns a fresh deployment id for a changed deployment.
- `ServiceResources`: `cpu` (cores) and `memory_mb` (MiB). Defaults are **0.5 CPU / 256 MiB**, configurable by the coordinator. They are implementation defaults for this milestone, not values selected by Request Understanding or the current planner. One replica only.
- `ProvisioningResult`: `campaign_id`, `deployment_id`, status `PROPOSE | FAILED`, optional `compose_yaml`, `service_name`, and `reason`. This is the agent output; there is no duplicate ProvisioningSpec wrapper.
- `AuthorizedProvisioning`: original `context`, validated `compose_yaml`, and `bundle_sha256`. Created by the worker's `authorize(context, proposal)` method; the context must come from the trusted coordinator, not be reconstructed from agent output.
- `ProvisioningWorkerResult`: ids, status `DEPLOYING | READY | FAILED | DELETED`, `project_name`, `service_name`, container ids, `service_endpoint` (Docker-network address), optional `host_endpoint` (laptop address), and reason. READY requires a successful readiness check. Execution results are produced by the executor, never by this worker.

The coordinator must pass only accepted campaigns. IMAGE is represented by the existing enum value `docker_image`. Existing `endpoint` targets bypass provisioning; this component rejects them if called. Port is required from Request Understanding. Nonempty `target.env` is rejected for V1. No secrets, startup overrides, storage, user mounts, build contexts or privileged settings are generated.

## Agent

`await ProvisioningAgent.propose(context)` validates the context, generates Compose YAML, checks it deterministically, and returns a proposal or failure. The production/default generator uses Gemini via the same adapter as Request Understanding, with an overall model-call timeout. Gemini receives deployment inputs and generation rules (not a pre-rendered manifest), returns a JSON Compose document, and the agent serializes it as YAML. Both the agent and demo default to Gemini; template mode requires explicit selection and is never an automatic fallback. No critic loop. Model errors and invalid output return FAILED.

An explicit `TemplateGenerator` provides the same real manifests without calling a model, for offline demos/tests. It is not presented as an LLM run. The small V1 deployment has no open-ended configuration decisions. Both modes pass identical deterministic checks.

## Worker

`authorize(context, proposal)` independently validates ids, image, port, resources, names and the complete allowed Compose document. Local worker policy caps CPU at 4 cores and memory at 4096 MiB by default; configurable by the operator, never the agent. Aggregate resource reservations remain future shared-policy work.

`await deploy(authorized)` revalidates the bundle/hash/policy; serializes operations on that deployment using a filesystem lock; writes a durable record before Docker changes; ensures the shared `atlas-local` network; invokes Compose without a shell; waits for readiness; persists and returns READY or FAILED. The worker needs Docker CLI + Compose and Docker Engine access. Agents do not.

Stable project/service names are derived from campaign and deployment ids. Repeat deployment of the same bundle reconciles and rechecks readiness. Reuse of an id with changed content is rejected. Records and manifests are stored under a configurable local state directory, which must be persistent when the harness runs in a container. Existing files survive process restarts. This is a single-host milestone backend, not a distributed job queue.

`get_status(campaign_id, deployment_id)` returns the last persisted operation result (not a live health guarantee). `await cleanup(campaign_id, deployment_id)` takes the same lock and removes only the recorded project's target container. It retains the shared network and images. Repeated cleanup succeeds. Failed deployments retain their records/container ids for cleanup. Cancellation of deployment records FAILED; the coordinator then requests cleanup. Each CLI call, model call and readiness wait is bounded.

## Networking and readiness

All target projects attach to the externally named Docker network `atlas-local`, with a unique service name. The executor/load-generator container must attach to that network. `service_endpoint` is `http://<unique-service-name>:<container-port>`; never pass localhost to a containerized executor.

The target also publishes a dynamically assigned port on 127.0.0.1 for laptop testing. A worker running on the host probes this address; a harness container uses `probe_mode="network"` and probes the service name directly. The worker performs HTTP readiness when `target.health_path` is supplied (2xx/3xx, without following redirects), otherwise it checks HTTP reachability with `HEAD /` (2xx–4xx, no redirects followed; 5xx fails). A 404/405/401 is acceptable only for this fallback because a specific root route is not required. This proves HTTP reachability, not application-level health. A TCP handshake alone is insufficient through Docker Desktop’s port forwarder. Probes run outside the target, so no curl/wget or shell is required inside its image. V1 supports HTTP targets.

## Validation and testing

- Contract/status invariants and round trips.
- Agent template and fake-Gemini paths; invalid image/port/env; model failure/timeout; forbidden or mismatched manifest fields.
- Independent worker validation; hash mismatch; limits; subprocess errors/timeouts; readiness failures; repeated deployment; restart/status; scoped, repeated cleanup; concurrent operation locks.
- Existing request tests continue to pass.
- An opt-in real Docker smoke test deploys a small HTTP image, probes it, checks resources, retries, and cleans up. A runnable demo uses a structured request through the real Request Understanding logic and Request Validator, then this provisioning flow. It does not claim to implement the rest of ATLAS or verify live Gemini without credentials.

## Integration boundaries

Coordinator and internal HTTP API bootstraps are still owned by their existing teams; the implementation exposes typed Python methods for them to call. No new application service is added. The harness remains the only component with Docker access. Request Validator's image-ownership placeholder is unchanged; authenticated uploads, registry authorization, global resource admission and cloud support remain outside this local implementation. The requester must use a trusted image supported by the laptop architecture.
