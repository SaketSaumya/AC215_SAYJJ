# Local Docker image uploads

The coordinator accepts an uploaded Docker image, keeps a trusted reference to it, and passes that
reference through Request Understanding and provisioning. The worker loads the actual image before
starting the service. No registry name is required; no Dockerfile is generated or built.

## Frontend

1. Export one Linux image for your Docker platform: `docker save -o service.tar your-image:tag`.
2. In New Test → Upload Image, select `service.tar`. Wait for validation.
3. Supply the container port and readiness path, then describe/review the test and approve it.

The raw archive and uncompressed layers must each total at most 2 GiB. AI-generated source-code
archives and dummy archives are not runnable Docker images and are rejected. Use `docker build`
first if you currently have only source code and a Dockerfile.

## API and contracts

- `POST /api/v1/uploads`: raw file body (`application/octet-stream`), returns `201` with
  `upload_id`, `kind`, `sha256`, `size_bytes`, and `image_config_digest`. Invalid archives return
  `422 UPLOAD_INVALID`; oversize uploads return `413`. Failed uploads leave no stored file.
- Include `upload_id` alongside `spec` in `POST /api/v1/campaigns`, or alongside `description`
  and `target` in `POST /api/v1/requests/preview`.
- The coordinator resolves the opaque ID within the current user's upload directory. It passes
  `Upload(kind="image_tar", path=<trusted path>, sha256=<stored checksum>)` in `CampaignRequest.upload`.
  Client-supplied/LLM-generated filesystem paths are not trusted.
- `CampaignRecord` retains the upload and its ID across clarification, review edits, restarts, and
  sibling campaigns. The shared `Target.upload` travels inside `ProvisioningContext`.
- The provisioning agent returns its normal `ProvisioningResult` with Compose YAML referencing a
  deterministic local image tag for the deployment. It needs no Docker or filesystem access.
- The existing harness validates that proposal. The worker validates and loads the archive, then
  deploys and returns its normal `ProvisioningWorkerResult`, including readiness and service URL.
  The executor still sends its results to the Result Processor.

## Storage and isolation

Compose mounts the `uploads` named volume at `/atlas-uploads` in the coordinator and read-only in
the harness. Both use `ATLAS_UPLOAD_ROOT=/atlas-uploads`. For host-based runs, configure the same
absolute upload directory in both services. Upload files are outside Git and persist across restarts.
There is no automatic deletion of accepted source uploads yet; retain them while campaigns/retries
need them. Temporary normalized archives are removed after import, and deployment tags are removed
on cleanup. Original image tags and other campaigns are preserved.

The shared archive validator checks the actual config and layers, rather than accepting a filename
such as `manifest.json` as evidence of a real image. Docker performs its own import validation and
the worker then performs readiness checks. Structurally valid images can still fail to start.

## Verification

Offline tests use structurally complete fixtures and explicit fake/template models. Docker tests
export a real nginx image, upload it through the public API, exercise the coordinator, real agents
and harness HTTP contracts, probe the deployed container, recover a lost deployment response, and
clean up. Parallel deployment tests verify independent ports/tags and that cleaning one campaign
leaves the other running. Live Gemini is not needed to exercise image import.
