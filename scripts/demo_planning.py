"""Run Planning with Gemini, without deploying or sending load."""

import asyncio
import logging

from atlas_agents.planning.agent import GeminiPlanningBackend
from atlas_agents.planning.service import ExperimentPlanningAgent
from atlas_contracts.planning import PlanningContext


def build_context() -> PlanningContext:
    # Demo input only; the Coordinator will supply this in production.
    return PlanningContext.model_validate({
        "campaign_id": "planning-demo",
        "iteration": 1,
        "campaign_spec": {
            "target": {
                "type": "docker_image",
                "image": "nginx:alpine",
                "port": 80,
            },
            "objective": {
                "type": "performance_characterization",
            },
            "workload": {
                "method": "GET",
                "path": "/",
                "target_rps": 100,
            },
            "constraints": {
                "budget": {
                    "max_experiments": 3,
                    "max_total_runtime_sec": 300,
                    "max_cost_usd": 5,
                },
                "execution": {
                    "max_rps": 200,
                    "max_concurrency": 20,
                    "max_experiment_duration_sec": 120,
                },
            },
        },
        "remaining_budget": {
            "experiments": 3,
            "runtime_seconds": 300,
            "cost_usd": 5,
        },
    })


async def main() -> int:
    context = build_context()

    backend = GeminiPlanningBackend()
    agent = ExperimentPlanningAgent(backend)

    print(f"Model: {backend.model}")
    print("Planning started...")

    result = await agent.plan(context)
    print(result.model_dump_json(indent=2))

    return 1 if result.type == "FAILED" else 0


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    # Show INFO logs from Planning without enabling all SDK debug logs.
    logging.getLogger("atlas_agents.planning").setLevel(logging.INFO)

    raise SystemExit(asyncio.run(main()))
