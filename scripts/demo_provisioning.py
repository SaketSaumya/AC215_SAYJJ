"""Real local deployment demo using Gemini; explicit template mode needs no credentials.

Run from the repository root after installing requirements-provisioning.txt.
This exercises the request/provisioning slice, not the unimplemented experiment loop.
"""
import argparse
import asyncio
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
for directory in ("shared/contracts", "src/agents-service", "src/harness-service"):
    sys.path.insert(0, str(ROOT / directory))

from atlas_agents.provisioning.agent import GeminiGenerator, TemplateGenerator
from atlas_agents.provisioning.service import ProvisioningAgent
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_contracts.provisioning import ProvisioningContext, ServiceResources
from atlas_contracts.request import CampaignRequest
from atlas_harness.provisioning_worker.worker import ProvisioningWorker, WorkerSettings
from atlas_harness.request_validator.validator import RequestValidator


class StructuredInputOnly:
    async def extract(self, prompt):
        raise RuntimeError("This demo supplies structured request input; no extraction call is needed")


async def build_context(image: str, port: int, health_path: str | None, campaign_id: str,
                        deployment_id: str, cpu: float = 0.5, memory_mb: int = 256) -> ProvisioningContext:
    request = CampaignRequest(request_id="demo-request", user_id="local-demo-user", session_id="demo-session", spec={
        "target": {"type": "docker_image", "image": image, "port": port, "health_path": health_path},
        "specs": [{"objective": {"type": "performance_characterization"},
                   "workload": {"method": "GET", "path": "/", "target_rps": 10}}],
    })
    understood = await RequestUnderstandingAgent(StructuredInputOnly()).understand(request)
    if understood.status.value != "RESOLVED":
        raise ValueError(understood.model_dump_json())
    validated = RequestValidator().validate(request.request_id, request.user_id, understood.specs,
                                            understood.total_budget_usd)
    if validated.status.value != "ACCEPTED":
        raise ValueError(validated.model_dump_json())
    return ProvisioningContext(campaign_id=campaign_id, deployment_id=deployment_id,
                               campaign=validated.specs[0], service=ServiceResources(cpu=cpu, memory_mb=memory_mb))


async def run(args):
    worker = ProvisioningWorker(WorkerSettings(state_dir=args.state_dir, probe_mode=args.probe_mode))
    if args.cleanup:
        result = await worker.cleanup(*args.cleanup)
        print(result.model_dump_json(indent=2) if result else "No recorded deployment; nothing removed.")
        return 1 if result and result.status.value == "FAILED" else 0
    context = await build_context(args.image, args.port, args.health_path, args.campaign_id,
                                  args.deployment_id, args.cpu, args.memory_mb)
    generator = TemplateGenerator() if args.generator == "template" else GeminiGenerator()
    proposal = await ProvisioningAgent(generator).propose(context)
    print(f"Generator: {args.generator}; request validated; agent status: {proposal.status.value}")
    if proposal.status.value != "PROPOSE":
        print(proposal.reason)
        return 1
    print(proposal.compose_yaml)
    authorized = worker.authorize(context, proposal)
    ready = False
    cleanup_failed = False
    try:
        result = await worker.deploy(authorized)
        print(result.model_dump_json(indent=2))
        ready = result.status.value == "READY"
    finally:
        if not args.keep or not ready:
            removed = await worker.cleanup(context.campaign_id, context.deployment_id)
            print("Cleanup:", removed.status.value if removed else "nothing to remove")
            cleanup_failed = removed is not None and removed.status.value != "DELETED"
    if args.keep and ready:
        print("Deployment kept. Clean it up using the same --state-dir and:")
        print(f"  python scripts/demo_provisioning.py --cleanup {context.campaign_id} {context.deployment_id}")
    return 0 if ready and not cleanup_failed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="nginx:alpine")
    parser.add_argument("--port", type=int, default=80)
    parser.add_argument(
        "--health-path", default=None, help="HTTP health path; omit to check HTTP reachability with HEAD /"
    )
    parser.add_argument("--cpu", type=float, default=0.5)
    parser.add_argument("--memory-mb", type=int, default=256)
    parser.add_argument("--generator", choices=("template", "gemini"), default="gemini",
                        help="Manifest generator (default: gemini); template is for offline testing")
    parser.add_argument("--probe-mode", choices=("host", "network"), default="host")
    parser.add_argument("--campaign-id", default="local-demo")
    parser.add_argument("--deployment-id", default=uuid.uuid4().hex)
    parser.add_argument("--state-dir", type=Path, default=ROOT / "runtime-artifacts" / "provisioning")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--cleanup", nargs=2, metavar=("CAMPAIGN_ID", "DEPLOYMENT_ID"))
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
