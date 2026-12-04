"""Local planning-to-execution demo: Gemini plans, then k6 tests fresh nginx.

Uses real Gemini planning and template provisioning, without a production Policy
Validator. Only the demo's own target and bounded local workload may execute.
"""

import argparse
import asyncio
from collections import Counter
import json
import logging
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
for source in ("shared/contracts", "src/agents-service", "src/harness-service"):
    sys.path.insert(0, str(ROOT / source))

from atlas_agents.provisioning.agent import TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_agents.planning.agent import GeminiPlanningBackend
from atlas_agents.planning.service import ExperimentPlanningAgent
from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.execution import ExecutionInput, ExecutionStatus
from atlas_contracts.planning import PlanningContext, RemainingBudget
from atlas_contracts.provisioning import DeploymentStatus, ProvisioningContext, ProvisioningStatus
from atlas_contracts.request import ValidationStatus
from atlas_harness.executor.k6.runtime import K6Runtime, RuntimeSettings
from atlas_harness.executor.executor import ExperimentExecutor
from atlas_harness.provisioning_worker.runtime import DockerCLI
from atlas_harness.provisioning_worker.worker import ProvisioningWorker, WorkerSettings
from atlas_harness.request_validator.validator import RequestValidator


TARGET_IMAGE = "nginx:alpine"
K6_IMAGE = "grafana/k6:1.0.0"
MAX_DEMO_VUS = 2  # independent local generator cap, not a concurrency-to-VU mapping


def build_context() -> ProvisioningContext:
    campaign = CampaignSpec.model_validate({
        "target": {"type": "docker_image", "image": TARGET_IMAGE, "port": 80, "health_path": "/"},
        "objective": {"type": "performance_characterization"},
        "workload": {"method": "GET", "path": "/", "target_rps": 5},
        "constraints": {
            "budget": {"max_experiments": 1, "max_total_runtime_sec": 60, "max_cost_usd": 1},
            "execution": {"max_rps": 5, "max_concurrency": 2, "max_experiment_duration_sec": 10},
        },
        "notes": (
            "Short local smoke test: prefer 1 second warm-up and 5 seconds measurement. "
            "The demo has an independent generator cap of 2 VUs: "
            "pre_allocated_vus <= max_vus <= 2. This cap is separate from max_concurrency. "
            "Propose one experiment; actual measurement validity is checked after execution."
        ),
    })
    checked = RequestValidator().validate("execution-demo", "local-demo-user", [campaign], 1)
    if checked.status != ValidationStatus.ACCEPTED:
        raise ValueError("The fixed demo campaign failed request validation")
    return ProvisioningContext(
        campaign_id="execution-demo-" + uuid.uuid4().hex,
        deployment_id="deployment-" + uuid.uuid4().hex,
        campaign=checked.specs[0],
    )


async def verify_target(cli, worker, context, deployment):
    """Inspect this demo's actual target immediately before sending load."""
    if worker.get_status(context.campaign_id, context.deployment_id) != deployment:
        raise ValueError("Worker deployment record changed")
    containers = json.loads(await cli.run(["inspect", *deployment.container_ids], 10))
    if len(containers) != 1:
        raise ValueError("The demo requires exactly one target container")
    container = containers[0]
    labels = container["Config"].get("Labels", {})
    network = container["NetworkSettings"].get("Networks", {}).get("atlas-local", {})
    if (not container["State"].get("Running")
            or container["Config"].get("Image") != TARGET_IMAGE
            or labels.get("atlas.managed") != "true"
            or labels.get("atlas.deployment") != deployment.project_name
            or labels.get("com.docker.compose.project") != deployment.project_name
            or labels.get("com.docker.compose.service") != deployment.service_name
            or deployment.service_name not in (network.get("Aliases") or [])):
        raise ValueError("Live target does not match this demo's deployment")


def count_requests(path: str) -> tuple[Counter, int]:
    phases = Counter()
    successful_measurements = 0
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            sample = json.loads(line)
            if sample.get("type") != "Point" or sample.get("metric") != "http_reqs":
                continue
            data = sample["data"]
            tags = data.get("tags") or {}
            phase = tags.get("phase", "unlabelled")
            count = data["value"]
            phases[phase] += count
            if phase == "measurement" and tags.get("status") == "200":
                successful_measurements += count
    return phases, successful_measurements


async def run(state_dir: Path, planner: ExperimentPlanningAgent | None = None) -> int:
    cli = DockerCLI()
    # Fail before provisioning if either image is absent. No implicit downloads.
    for image in (TARGET_IMAGE, K6_IMAGE):
        try:
            await cli.run(["image", "inspect", image], 10)
        except Exception:
            print(f"Cannot inspect {image}. Check Docker Desktop, then run: docker pull {image}")
            return 1

    context = build_context()
    print(f"Campaign: {context.campaign_id}")
    print(f"State directory: {state_dir.resolve()}")
    print("Local test: GET /, 5 RPS, at most 10s including warm-up, at most 2 VUs.")
    print("Planning with Gemini; provisioning uses an offline template.")
    budget = context.campaign.constraints.budget
    planning_context = PlanningContext(
        campaign_id=context.campaign_id, campaign_spec=context.campaign, iteration=1,
        remaining_budget=RemainingBudget(
            experiments=budget.max_experiments, runtime_seconds=budget.max_total_runtime_sec,
            cost_usd=budget.max_cost_usd,
        ),
    )
    try:
        if planner is None:
            planner = ExperimentPlanningAgent(GeminiPlanningBackend())
        planning_result = await planner.plan(planning_context)
        planning_directory = state_dir / "planning" / context.campaign_id
        planning_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        (planning_directory / "result.json").write_text(
            planning_result.model_dump_json(indent=2), encoding="utf-8",
        )
        print("Planning result:")
        print(planning_result.model_dump_json(indent=2))
        if planning_result.type == "STOP":
            print("Planner recommended STOP; no target deployed or load sent.")
            return 0
        if planning_result.type == "FAILED":
            print("Planning failed; no target deployed or load sent.")
            return 1
        load = planning_result.proposal.load
        # Demo-specific deterministic admission, never silently clamp model output.
        if (load.rate_rps != 5 or load.total_duration_seconds > 10
                or load.max_vus > MAX_DEMO_VUS):
            print("Proposal exceeds the local demo limits; no target deployed or load sent.")
            return 1
    except Exception as exc:
        print(f"Planning setup failed ({type(exc).__name__}). Check GEMINI_API_KEY and model configuration.")
        return 1

    worker = ProvisioningWorker(WorkerSettings(state_dir=state_dir / "provisioning"))
    runtime = K6Runtime(RuntimeSettings(state_dir=state_dir / "execution", image=K6_IMAGE))
    code = 1
    print(f"Deployment: {context.deployment_id}")
    try:
        proposal = await ProvisioningAgent(TemplateGenerator()).propose(context)
        if proposal.status != ProvisioningStatus.PROPOSE:
            raise ValueError("Template provisioning failed")
        authorized = worker.authorize(context, proposal)
        deployment = await worker.deploy(authorized)
        print(f"Target: {deployment.status.value}")
        if deployment.status != DeploymentStatus.READY:
            print(deployment.reason)
        else:
            await verify_target(cli, worker, context, deployment)
            request = ExecutionInput(
                campaign_id=context.campaign_id,
                experiment_id="experiment-" + uuid.uuid4().hex,
                run_id="run-" + uuid.uuid4().hex,
                campaign_spec=context.campaign,
                experiment_spec=planning_result.proposal,
                deployment=deployment,
            )

            async def verify_execution(candidate):
                # This demo binds the accepted model proposal to its fresh target.
                # Production must verify a Policy Validator authorization here.
                if candidate != request:
                    raise PermissionError("Only the accepted demo request may execute")
                await verify_target(cli, worker, context, deployment)

            async with ExperimentExecutor(
                state_dir=state_dir / "executor", runtime=runtime, verify_execution=verify_execution,
            ) as executor:
                handle = await executor.submit(request, idempotency_key=request.run_id)
                print(f"Submitted: {handle.run_id}")
                record = await executor.wait(handle.run_id)
            print(record.model_dump_json(indent=2))
            if record.status == ExecutionStatus.SUCCEEDED and record.result.artifacts.raw_metrics:
                phases, successful = count_requests(record.result.artifacts.raw_metrics)
                print("HTTP request samples by phase:", dict(phases))
                print("Measurement HTTP 200 requests:", successful)
                if successful > 0:
                    code = 0
                else:
                    print("Smoke check failed: no measurement HTTP 200 samples.")
    except Exception as exc:
        print(f"Demo failed ({type(exc).__name__}). Retained records are under {state_dir.resolve()}.")
    finally:
        try:
            removed = await worker.cleanup(context.campaign_id, context.deployment_id)
            print("Target cleanup:", removed.status.value if removed else "nothing created")
            if removed is not None and removed.status != DeploymentStatus.DELETED:
                code = 1
                print("Target cleanup failed. Retry using the retained provisioning records.")
        except Exception as exc:
            code = 1
            print(f"Target cleanup failed ({type(exc).__name__}); provisioning records were retained.")
    return code


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("atlas_agents.planning").setLevel(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=ROOT / "runtime-artifacts" / "execution-demo")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args.state_dir.resolve()))
    except KeyboardInterrupt:
        print("Demo interrupted; inspect retained records if cleanup did not complete.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
