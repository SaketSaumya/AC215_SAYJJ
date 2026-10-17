"""Demo: real Gemini -> Request Understanding -> Request Validator.

Plays the Coordinator: keeps the draft between rounds, answers follow-up questions,
then validates the resolved specs. Run from the repo root:

    export GEMINI_API_KEY=...            # optional: GEMINI_MODEL to pick another model
    export ATLAS_SAMPLE_ENDPOINTS=http://localhost:3333   # QuickPizza running locally (see the README)
    PYTHONPATH=shared/contracts:src/agents-service:src/harness-service \
        uv run --python 3.12 --with pydantic --with google-genai \
        python scripts/demo_request.py [--interactive] [--verbose]
"""

import argparse
import asyncio
import json
import os
import re
import sys
import uuid
from collections.abc import Callable

from atlas_contracts.campaign import CampaignSpec
from atlas_contracts.request import (
    CampaignRequest,
    FieldSource,
    RequestUnderstandingResult,
    UnderstandingStatus,
)
from atlas_agents.request_understanding.service import RequestUnderstandingAgent
from atlas_harness.request_validator.validator import HttpProbe, PlatformLimits, RequestValidator

USER_ID = "demo-user"
SAMPLE_URL = PlatformLimits().sample_endpoints[0]  # ATLAS_SAMPLE_ENDPOINTS, e.g. http://localhost:3333

# (title, the user's first message, then their answers to follow-up questions)
EXAMPLES = [
    ("Several campaigns on the sample service (real health check)",
     [f"Load test {SAMPLE_URL} (health check at /ready) GET /: test at 10 RPS and at 100 RPS, "
      "and also find max capacity with p99 under 200ms. Budget $2."]),
    ("Docker image, port asked in a follow-up",
     ["Test my image remi/shop:1.0, POST /order, find max capacity with p99 under 300ms",
      "8080, and make it p95 instead"]),
    ("Git repository (not supported yet)",
     ["Benchmark my repo https://github.com/someone/shop"]),
]


async def converse(agent: RequestUnderstandingAgent, next_message: Callable[[list[str]], str | None],
                   verbose: bool = False) -> None:
    """One request, round by round, until it is resolved, unsupported, or the user stops."""
    session_id = f"demo-{uuid.uuid4().hex[:8]}"
    draft, questions = None, []
    for round_number in range(1, 10):
        message = next_message(questions)
        if not message:
            print("  (no answer, stopping)")
            return
        print(f"\n  user> {message}")
        request_id = f"{session_id}-r{round_number}"
        result = await agent.understand(CampaignRequest(
            request_id=request_id, user_id=USER_ID, session_id=session_id, intent=message, draft=draft,
        ))
        print(f"  agent: {result.status.value}")

        if result.status is UnderstandingStatus.INCOMPLETE:
            print(f"    missing: {', '.join(result.missing_fields)}")
            for q in result.clarification_questions:
                print(f"    question: {q}")
            draft, questions = result.draft, result.clarification_questions  # what the Coordinator would save
            continue
        if result.status is UnderstandingStatus.UNSUPPORTED:
            print(f"    reason: {result.reason}")
            return
        show_resolved(result, verbose)
        validator = RequestValidator(probe=HttpProbe())  # really calls the endpoint's health path
        validation = validator.validate(request_id, USER_ID, result.specs, result.total_budget_usd)
        print(f"  validator: {validation.status.value}")
        for issue in validation.issues:
            print(f"    {issue.code.value} at {issue.field}: {issue.message}")
        return


OBJECTIVES = {"performance_characterization": "performance", "capacity_estimation": "capacity",
              "bottleneck_diagnosis": "bottleneck"}


def show_resolved(result: RequestUnderstandingResult, verbose: bool) -> None:
    t = result.specs[0].target  # shared by every campaign
    where = t.url if t.url else f"{t.image}, port {t.port}"
    if t.health_path:
        where += f" (health check {t.health_path})"
    print(f"    target: {t.type.value} {where} | total budget ${result.total_budget_usd:.2f}")
    for i, spec in enumerate(result.specs):
        print(f"    {summary(i, spec, result.field_sources)}")
        if verbose:
            print(f"      {json.dumps(spec.model_dump(mode='json', exclude_defaults=True))}")
    count = len(result.specs)
    print(f"    from the user: {grouped(result.field_sources, FieldSource.USER, count)}")
    print(f"    defaults:      {grouped(result.field_sources, FieldSource.DEFAULT, count)}")


def summary(i: int, spec: CampaignSpec, sources: dict[str, FieldSource]) -> str:
    """e.g. 'campaign 3: capacity, p99 < 200ms | GET / | budget $0.66, 2 experiments'"""
    what = OBJECTIVES[spec.objective.type.value]
    if spec.workload.target_rps:
        what += f" @ {spec.workload.target_rps} RPS"
    slo = spec.slo
    stated = [  # only the SLOs the user gave; the error-rate default is not news
        label for field, label in (
            ("p95_latency_ms", f"p95 < {slo.p95_latency_ms:g}ms" if slo.p95_latency_ms else ""),
            ("p99_latency_ms", f"p99 < {slo.p99_latency_ms:g}ms" if slo.p99_latency_ms else ""),
            ("max_error_rate", f"errors < {slo.max_error_rate * 100:g}%" if slo.max_error_rate is not None else ""),
        ) if sources.get(f"specs[{i}].slo.{field}") is FieldSource.USER
    ]
    if stated:
        what += ", " + ", ".join(stated)
    b = spec.constraints.budget
    return (f"campaign {i + 1}: {what} | {spec.workload.method.value} {spec.workload.path} "
            f"| budget ${b.max_cost_usd:.2f}, {b.max_experiments} experiments")


def grouped(sources: dict[str, FieldSource], source: FieldSource, count: int) -> str:
    """Field names without the specs[i] prefix; a field that only some campaigns have names them."""
    campaigns: dict[str, list[int]] = {}
    for path, s in sources.items():
        if s is not source:
            continue
        m = re.match(r"^specs\[(\d+)\]\.(.+)$", path)
        name = m.group(2) if m else path
        name = name.removeprefix("constraints.budget.").removeprefix("constraints.execution.")
        campaigns.setdefault(name, [])
        if m:
            campaigns[name].append(int(m.group(1)) + 1)
    return ", ".join(
        f"{name} (campaign {', '.join(map(str, nums))})" if nums and len(nums) < count else name
        for name, nums in campaigns.items()
    )


def scripted(messages: list[str]) -> Callable[[list[str]], str | None]:
    remaining = list(messages)
    return lambda questions: remaining.pop(0) if remaining else None


def typed(questions: list[str]) -> str | None:
    return read_line("\n  your answer> " if questions else "\nyour request (empty to quit)> ")


def read_line(prompt: str) -> str | None:
    """input() that returns None at end of input (Ctrl-D or a closed pipe) instead of raising."""
    try:
        return input(prompt).strip()
    except EOFError:
        return None


async def run(agent: RequestUnderstandingAgent, interactive: bool, verbose: bool = False) -> None:
    if interactive:
        while True:
            try:
                await converse(agent, typed, verbose)
            except Exception as e:  # keep the session going after a failed model call
                print(f"  error: {type(e).__name__}: {e}")
            if (read_line("\nanother request? [y/N] ") or "").lower() != "y":
                return
    for title, messages in EXAMPLES:
        print(f"\n===== {title}")
        try:
            await converse(agent, scripted(messages), verbose)
        except Exception as e:
            print(f"  error: {type(e).__name__}: {e}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interactive", action="store_true", help="type your own request and answers")
    parser.add_argument("--verbose", action="store_true", help="also print each campaign's full JSON")
    args = parser.parse_args()
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("Set GEMINI_API_KEY first (see the top of this file).")
    agent = RequestUnderstandingAgent()  # GeminiLLM, model from GEMINI_MODEL or the default
    print(f"model: {agent.llm.model}")
    asyncio.run(run(agent, args.interactive, args.verbose))


if __name__ == "__main__":
    main()
