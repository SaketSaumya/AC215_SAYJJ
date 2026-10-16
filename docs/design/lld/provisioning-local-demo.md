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
