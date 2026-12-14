# Request Validator

**Owner:** Jiaqing (Remi). **Design:** [Request Understanding & Validation LLD](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/request.md) ([original on HackMD](https://hackmd.io/XgUbEBolRlCEihf9sVXxpQ?view))

Deterministic checks on the `CampaignSpec`s of one request, once, before any experiment runs. It reports every failed check: `BLOCKED` if the user can fix it, `REJECTED` if it is not allowed (unsupported target, not authorized), otherwise `ACCEPTED` with the specs.

| File | Purpose |
|---|---|
| `validator.py` | `RequestValidator.validate(request_id, user_id, specs, total_budget_usd)`: schema, scope, constraints against `PlatformLimits`, per-second cost, one shared target, campaign budgets within the total, at most 5 campaigns, authorization, endpoint reachability |

**Uploaded files.** A `docker_image` target needs `target.upload` (an image tar from `docker save`, or a zip with a Dockerfile and the source; the Coordinator passes its file path) or an image name. `_check_upload` checks the file without running it: present, not empty, at most `max_upload_bytes` (2 GB, also for the unzipped size), an uncompressed tar with `manifest.json` / `index.json`, a zip with a top-level `Dockerfile` (or inside one top folder) and no absolute, `..` or symlink entries. Failures are `UPLOAD_INVALID` (BLOCKED). When `ATLAS_UPLOAD_ROOT` is set, an upload outside it is `NOT_AUTHORIZED` (REJECTED), checked before the file is opened. Loading or building the image is Provisioning's job.

**Endpoint health check.** `HttpProbe` sends `GET url + health_path` (or `/`), 3 s timeout, healthy on 2xx/3xx; it runs only after authorization passes. `RequestValidator` defaults to `no_probe` so tests never touch the network; pass `RequestValidator(probe=HttpProbe())` for real checks. Docker images are not probed: nothing is running before provisioning, and the Provisioning Worker checks readiness.

**Sample service address.** In MVP1 the only allowed endpoint is our sample service, read from `ATLAS_SAMPLE_ENDPOINTS` (comma-separated, default `http://quickpizza:3333`). When QuickPizza runs locally (`docker run --rm -d -p 3333:3333 --name quickpizza ghcr.io/grafana/quickpizza-local:latest`), set `export ATLAS_SAMPLE_ENDPOINTS=http://localhost:3333`.

Image ownership (`AllowAllOwnership`) is a placeholder until the database client exists. `PlatformLimits` will be replaced by the shared `PlatformPolicy`. Issue fields name the campaign, e.g. `specs[1].slo`.

Manifest validation is deliberately not part of this component (open issues #3 and #12).

## Tests

From the repo root:

```bash
PYTHONPATH=shared/contracts:src/harness-service \
  uv run --python 3.12 --with pydantic --with pytest python -m pytest src/harness-service/tests/unit
```

The health check tests start a throwaway local server with `http.server`; they need neither QuickPizza nor Docker.

To see it validate real Gemini output against a live QuickPizza, run the demo described in the [Request Understanding README](../../../agents-service/atlas_agents/request_understanding/README.md#demo-with-real-gemini) (needs `GEMINI_API_KEY`).
