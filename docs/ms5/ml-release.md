# Automated extraction-model release

This workflow extends the existing Qwen/LoRA Vertex pipeline; it does not retrain Gemini or replace the application's default Gemini configuration. It deploys the separately served request-extraction model to an explicitly configured Vertex endpoint.

## Trigger and data contract

After setup, `ML_RELEASE_ENABLED=true` enables main-push triggers for changes to extraction code/configuration, the training image/dependencies, the production extraction prompt, or the workflow. Manual dispatch is also supported on main only. PRs run CPU model/data/release tests without cloud credentials; they never launch paid training.

For new labeled data, upload a versioned directory containing `train.jsonl`, `val.jsonl`, `test.jsonl` to the existing ML bucket and change `configs/data-source.json`'s `source_uri` in a reviewed PR. Merging that manifest triggers retraining. Merely changing an arbitrary GCS object does not trigger this workflow. Do not overwrite dataset versions. A blank URI generates the existing seeded 1,600/200/250 synthetic splits.

Every example has `draft` (object), `questions` (list), `message` (string), and `output` (object). Preparation rejects empty splits, invalid shapes and examples shared across splits, then writes canonical JSONL plus a SHA-256/count manifest into a unique run directory. Training and evaluation use that snapshot. Sensitive production inputs must not be committed or uploaded as training data without review.

## Release sequence

CPU contract/safety tests → build tagged training/serving image → prepare data → train/evaluate → metric gate → merge adapter → recheck metrics → register model → deploy to the configured endpoint → verify a prediction from the new deployment → remove the old deployment.

The gates are fixed and checked before registration/deployment:

| Held-out metric | Required value |
|---|---|
| Valid JSON rate | ≥ 0.99 |
| Field F1 | ≥ 0.95 |
| Invented-field rate | ≤ 0.15 |

Missing, nonnumeric, nonfinite, and out-of-range metrics fail closed. A pipeline whose conditional merge was skipped does not count as a deployable success. Serving smoke verification checks candidate identity and valid JSON; it is not a second full benchmark. Synthetic evaluation does not establish production-domain generalization.

Use a dedicated endpoint with no concurrent manual or external deployment writers. GitHub concurrency serializes this workflow, not other tools.

The previous serving model stays allocated until candidate verification; custom traffic splits are refused. Failed deployment/verification attempts restore previous traffic and remove only new deployments. Writes are not blindly retried. If a timed-out deployment has not appeared in the endpoint inventory, recovery is unverified: inspect Vertex operations before retrying because the operation may still complete later. Recovery metadata and outcomes are saved before mutation. Forced runner termination can still require manual recovery; inspect the saved endpoint/model IDs and traffic before retrying. A second GPU's serving quota may be needed temporarily; the script never evicts a serving model to free quota.

## Setup still required

The existing ML project is `project-4ac7148a-da89-4827-87d` in `us-central1`, not the application project. An owner must provision/approve the dedicated main-and-production-restricted GitHub identity and an endpoint in this project. Do not reuse the application deployer or attach the trainer's broad rights to arbitrary PR jobs.

Set repository variables:

- `ML_WORKLOAD_IDENTITY_PROVIDER`: the reviewed WIF provider trusting only this repository's main production workflow.
- `ML_DEPLOY_SERVICE_ACCOUNT`: dedicated orchestrator account.
- `ML_ENDPOINT`: full `projects/PROJECT/locations/us-central1/endpoints/ID` name. No existing endpoint was listed in the December 12 check.
- `ML_RELEASE_ENABLED=true`: enable only after setup validation and a supervised first run.

The identity needs Cloud Build submission/source staging and image publication via a build identity; pipeline create/get/cancel; actAs on the existing `atlas-trainer` runtime; model upload/get and endpoint get/deploy/undeploy/update/predict; and read access to this pipeline's GCS outputs. The trainer retains its existing bucket, GPU and W&B Secret Manager access. Review exact resource-scoped IAM bindings with the project owner before applying them; this PR does not create grants or grant project-wide admin access.

The workflow uses a locked CPU-only SDK environment. The existing training image supplies GPU/training dependencies. ML concurrency is serialized. Training waits at most three hours and requests cancellation on timeout; Cloud Build is bounded to one hour; the workflow has a 350-minute timeout. A running endpoint continues to incur serving costs until undeployed. Main merges enable no paid ML run while the flag is unset.

## Evidence needed to claim completion

Download `model-release-SHA-ATTEMPT` with dataset fingerprint, source commit/image, pipeline resource, metrics, compiled spec, recovery state and outcome. Record Vertex training completion, the threshold decision and a verified new serving model. Current tests use fake SDK operations; no fresh GPU run or promotion is claimed by this PR. Use the existing `extraction.submit undeploy` operator command only when intentionally retiring the entire endpoint.
