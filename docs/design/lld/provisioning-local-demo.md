# Local provisioning: run and integrate

Requires Python 3.12+ and Docker Desktop running (Compose included). Run from the repository root.

## Install and test

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-provisioning.txt
python -m pytest
```

The regular suite uses fake model/CLI responses and a local HTTP server. The real Docker test is opt-in:

```bash
ATLAS_DOCKER_TESTS=1 python -m pytest src/harness-service/tests/integration/test_provisioning_docker.py -v
```

It pulls `nginx:alpine` if needed, provisions an actual container, verifies CPU/memory limits,
HTTP readiness, access from a separate container on the executor network, retry/restart behavior,
and cleanup. It leaves the shared network and cached image for later use. Test targets are removed.

## Demo with Gemini and an actual container

Set `GEMINI_API_KEY` in your shell before running (do not commit it).

```bash
python scripts/demo_provisioning.py --health-path /
# Keep it running so you can open the printed host_endpoint in your browser:
python scripts/demo_provisioning.py --health-path / --keep
# Then use the identifiers printed by the demo:
python scripts/demo_provisioning.py --cleanup CAMPAIGN_ID DEPLOYMENT_ID
```

The demo feeds structured input through Request Understanding and Request Validator, generates
Compose configuration using Gemini from deployment inputs, serializes it as YAML, validates it inside the harness worker, deploys
it through Docker Desktop, waits for readiness, and cleans up unless `--keep` is set. It does not
run the planner/executor/result processor. The existing request image-ownership check is still
an allow-all placeholder, so use trusted local demo images.

Custom target example:

```bash
python scripts/demo_provisioning.py --image your-image:tag --port 8080 --cpu 0.5 --memory-mb 256
```

Omitting `--health-path` checks HTTP reachability using `HEAD /` and accepts 2xx–4xx responses
(including 404/405 when no root/HEAD route exists); 5xx fails. Supplying a health path requires
HTTP 2xx/3xx from that path. A TCP handshake alone can falsely pass through Docker Desktop’s
port forwarder, so it is not used as readiness. There is no
assumption that the target contains curl, wget, Python, or any other probing tool. Match the
image's architecture to your laptop. Image environment/entrypoint defaults still apply; ATLAS
does not introduce overrides. Request-level `env` is rejected for V1.

## Offline testing mode

To test deployment without a model call, explicitly select template mode:

```bash
python scripts/demo_provisioning.py --generator template --health-path /
```

Both `ProvisioningAgent()` and the demo default to Gemini. `GEMINI_MODEL` optionally selects
its model. Gemini receives deployment inputs and generation rules, not a pre-rendered manifest;
its returned Compose document is checked against the deterministic V1 contract. Template mode
is only for repeatable offline testing. There is no automatic fallback if Gemini fails.
Invalid/model-timeout output returns FAILED without invoking Docker. Cleanup needs no API key.

## Coordinator integration

Construct `ProvisioningContext(campaign_id=..., deployment_id=..., campaign=accepted_spec)`.
Use a fresh deployment id for each new target/configuration, and the same id to retry the same
operation. ServiceResources defaults to 0.5 CPU/256 MiB; the coordinator can explicitly supply
other operator-approved values. No current planning output is needed.

Call `agent.propose`, then `worker.authorize(original_context, result)`, then `await worker.deploy`.
On READY, join with the authorized experiment plan and pass `service_endpoint` to the executor.
On FAILED or cancellation, call cleanup. Clean up after execution even if result processing fails.
The worker returns no metrics or experiment evidence.

For the four-container deployment, attach harness and load-generator containers to the existing
external `atlas-local` network. Use network probe mode in the harness. Install Docker CLI + Compose
in its image and configure access to Docker Desktop's Engine; mounting the Docker socket grants
control of that Engine and belongs only in the trusted harness container. Persist its deployment
state directory. Host access to a published random port is separate from executor access via DNS.

The component libraries and demo are implemented here. Shared HTTP server bootstraps, the full
four-service Compose stack, coordinator scheduling, and the experiment execution loop remain
separate integration work; no pretend endpoints or dummy success results are supplied.


## Coordinator integration and recovery

The full application now defaults to `ATLAS_PROVISIONING=gemini`, matching the standalone demo. A missing key is a startup error; the explicit `template` mode is for offline tests. Gemini generates Compose for the supplied image. It does not build a Dockerfile. Planning and provisioning generation still start concurrently, using the campaign's current service configuration.

Before calling the worker's deploy endpoint, the coordinator commits the round's deployment ID, exact authorized Compose bundle, and a flag indicating that the deployment may exist. On retry, it looks up the same ID and reconciles that saved bundle if the worker has no record or is still `DEPLOYING`. A lost response never requires a fresh deployment ID. A stop can therefore find and clean up the deployment even if the latest step's save was rejected. The worker records deletion tombstones to reject delayed deploy requests after cleanup.

Cleanup completes only when the worker returns `DELETED`. A `FAILED` result leaves cleanup pending. After three transient retries the campaign takes the failure path, but deletion is still retried every 60 seconds until confirmed; no success event or finished report is produced while resources may remain.

Default deadlines are 90 seconds per Gemini call, 240 seconds for provisioning generation including adapter retries, and 300 seconds for the coordinator's agent request. Provisioning disables nested SDK retries. Worker deployment has a 240-second overall operation deadline; cleanup has 45 seconds. Both allow up to 10 seconds to acquire the deployment lock and up to 10 seconds for failure inspection. Coordinator HTTP deadlines are 300 seconds for deployment and 90 seconds for cleanup. The coordinator renews its campaign lease every third of the lease period while a step is running.

Every 60 seconds, between workflow steps, the existing coordinator runner supplies a complete list of unfinished campaign IDs to the existing harness `/internal/v1/cleanup/orphans` endpoint. A failed inventory read prevents the sweep. The worker removes at most one inactive deployment per call, only if its durable record is at least an hour old (the endpoint accepts a minimum age of five minutes). It rechecks record age under the deployment lock and uses normal manifest, hash and Docker ownership checks. Fresh deployments and every active campaign are protected. It does not prune Docker, remove unrelated containers, or recover containers whose durable records have been lost. Retain the harness runtime directory and use the coordinator's database storage for restart recovery.


To run the combined regression suite from a root virtual environment, install all three service packages and the persistence package:

```bash
python -m pip install -e shared/contracts -e shared/persistence -e src/agents-service -e src/harness-service -e src/coordinator-service pytest-asyncio
python -m pytest -o asyncio_mode=auto tests src/agents-service/tests src/harness-service/tests src/coordinator-service/tests
ATLAS_DOCKER_TESTS=1 python -m pytest -o asyncio_mode=auto src/harness-service/tests/integration/test_provisioning_docker.py src/coordinator-service/tests/integration/test_provisioning_services.py
```

The Docker service-integration test uses the real HTTP contracts and real containers with explicit template generation. It simulates a lost deployment response, checks that the coordinator recovers the same deployment, then stops and removes it. It does not call Gemini or run a k6 experiment. PostgreSQL/MongoDB tests require the test database URLs described in `src/coordinator-service/tests/conftest.py`.
