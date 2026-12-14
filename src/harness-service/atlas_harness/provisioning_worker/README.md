# Provisioning worker

Owner: Akul. [Local design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/provisioning.md).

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

See the [demo guide](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/provisioning-local-demo.md).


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


## Git repository targets

For `target.git = {url, ref}` (a `docker_image` target without `image` or `upload`), both manifest generators use
`atlas-git/<deployment-project>:local`. Before Compose starts anything, the worker:

1. Shallow-fetches `ref` (branch, tag or commit; the remote's default branch when omitted) into
   `<state_dir>/<project>/source` with `git` over https only: no credential helpers, prompts, hooks, submodules,
   redirects or other protocols. The host must be on `ATLAS_ALLOWED_GIT_HOSTS` (default `github.com`, `gitlab.com`,
   `bitbucket.org`, `codeberg.org`): the Request Validator checks it, and the worker checks it again before cloning.
2. Rejects checkouts above `max_source_bytes` (500 MB) and repositories without a top-level `Dockerfile`.
3. Records the commit in `source-commit`, runs `docker build` (Buildx) into the deployment's tag, verifies the tag,
   and deletes the checkout whatever the outcome.
4. Deploys with `--pull never`. Cleanup removes the tag exactly like an upload's.

Cloning and building get `build_timeout_seconds` (600 s) on top of `deploy_timeout_seconds`; the coordinator's
deploy call allows 900 s. Every round rebuilds, and Docker's layer cache makes a rebuild of the same commit quick.
The Kubernetes backend does not build: push the image to Artifact Registry and give it as `image`.


## Running endpoints

Nothing is deployed for an `endpoint` target. `ExternalEndpoints.register` (`POST /internal/v1/endpoints`) checks
that the origin is on the allowlist (`atlas_harness.endpoint_allowlist`: `ATLAS_ALLOWED_ENDPOINTS` plus an
administrator's additions, read on every use), probes
`url + health_path` (up to 3 attempts), and records a READY deployment with `backend = "external"` and
`service_endpoint = <origin>`. The Executor's usual rule therefore still holds: k6 runs only against a READY
deployment this service recorded, and `verify_execution` re-checks the allowlist before every run. Cleanup only
forgets the registration; the endpoint is the user's and stays running. `GET /internal/v1/endpoints` lists the
allowlist for the New Test screen.
