# Provisioning worker

Owner: Akul. [Local design](../../../../docs/design/lld/provisioning.md).

Existing deterministic harness component; no separate manifest validator service is added.

```python
worker = ProvisioningWorker(WorkerSettings(state_dir=Path("runtime-artifacts/provisioning")))
authorized = worker.authorize(original_context, agent_result)
result = await worker.deploy(authorized)
status = worker.get_status(context.campaign_id, context.deployment_id)
removed = await worker.cleanup(context.campaign_id, context.deployment_id)
```

`authorize` independently checks the original coordinator context, complete Compose allowlist and
operator resource caps. `deploy` rechecks the hash and constraints, persists operation state,
applies through Compose, probes readiness and returns a typed result. Invalid authorization/id
reuse raises `ValueError` before deployment; Docker/readiness failures return `FAILED`.
Lock timeout raises `TimeoutError`; retry later. Async cancellation is recorded and propagated.
Unknown cleanup returns `None` and deletes nothing. Cleanup failures are retryable.

`service_endpoint` is for an executor on the `atlas-local` network. `host_endpoint` is for the laptop.
A containerized harness also joins this network and uses `WorkerSettings(probe_mode="network")`.
The worker needs Docker CLI, the Compose plugin and access to the Docker Engine; agents do not.
Persist `state_dir` in a volume when containerizing. It is a single-host local backend, not a queue.
`get_status` reports saved operation state; it does not perform a new health check.

The coordinator calls these methods through the team's future internal API. Do not expose Docker
operations directly to public user requests. Authentication, image ownership and aggregate
resource reservations remain team integration responsibilities.

See the [demo guide](../../../../docs/design/lld/provisioning-local-demo.md).


## Uploaded Docker images

For `target.upload.kind = image_tar`, an image name is optional. Both manifest generators use
`atlas-upload/<deployment-project>:local`. The agent only generates Compose YAML; it does not
read the archive or call Docker. The coordinator retains the trusted upload across clarification
rounds and sibling campaigns.

Before deployment, the worker rechecks the stored SHA-256, upload-root containment, Docker save
manifest, config digest, referenced layers and their uncompressed checksums. It creates a temporary
normalized archive containing only that image and its deployment-specific tag, runs `docker image
load`, verifies the loaded tag, and deploys with `--pull never`. This supports classic Docker save
and Docker Desktop archives containing both `manifest.json` and OCI blobs. The original archive's
tags are never imported. A Linux image for the local Docker platform is required.

Malformed/dummy files fail before `docker load`; Docker load failures return `FAILED` before Compose
starts a container. Missing executables, an incompatible architecture, or a failed health check can
still fail deployment even for a structurally valid archive. Cleanup removes the deployment's tag
after its container, preserving other campaigns' tags. The temporary load tar is always removed.
The original upload remains available for retries and subsequent campaigns.

Only a single-image `docker save` tar is supported. A source-code tar, `docker export` filesystem,
OCI-only archive, multi-image archive, Dockerfile ZIP, or compressed outer `.tar.gz` is unsupported.
