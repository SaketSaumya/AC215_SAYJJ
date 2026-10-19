import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from atlas_agents.planning.agent import GeminiPlanningBackend
from atlas_agents.planning.service import ExperimentPlanningAgent
from atlas_contracts.planning import (
    Critique,
    PlanningContext,
    ProposeResult,
    StopResult,
)


@pytest.fixture
def context():
    return PlanningContext.model_validate({
        "campaign_id": "campaign-1",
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


def proposal(rate=100):
    return ProposeResult.model_validate({
        "proposal": {
            "load": {
                "rate_rps": rate,
                "duration_seconds": 60,
                "warmup_seconds": 10,
                "pre_allocated_vus": 10,
                "max_vus": 20,
            },
            "hypothesis": "Measure performance at the requested load.",
        },
        "justification": {
            "rationale": "Use the user's fixed RPS within the runtime budget.",
        },
    })


class FakeBackend:
    def __init__(self, decisions, verdicts):
        self.decisions = iter(decisions)
        self.verdicts = iter(verdicts)
        self.calls = []
        self.revision_critiques = []

    async def generate(self, context):
        self.calls.append("generate")
        return next(self.decisions)

    async def review(self, context, decision):
        self.calls.append("review")
        return Critique(verdict=next(self.verdicts))

    async def revise(self, context, decision, critique):
        self.calls.append("revise")
        self.revision_critiques.append(critique)
        return next(self.decisions)


def test_first_proposal_passes(context):
    decision = proposal()
    backend = FakeBackend([decision], ["PASS"])

    result = asyncio.run(
        ExperimentPlanningAgent(backend).plan(context)
    )

    assert result == decision
    assert backend.calls == ["generate", "review"]


def test_backend_error_logs_category_without_credentials(context, caplog):
    class FakeAPIError(Exception):
        code = 403

    class BrokenBackend:
        async def generate(self, context):
            raise FakeAPIError("secret-test-key and private request body")

    result = asyncio.run(
        ExperimentPlanningAgent(BrokenBackend()).plan(context)
    )

    assert result.type == "FAILED"
    assert result.reason == "MODEL_ERROR"
    assert "exception=FakeAPIError" in caplog.text
    assert "http_status=403" in caplog.text
    assert "secret-test-key" not in caplog.text
    assert "private request body" not in caplog.text
    assert "secret-test-key" not in result.model_dump_json()


def test_revision_then_pass(context):
    initial = proposal()
    revised = proposal().model_copy(update={
        "justification": initial.justification.model_copy(update={
            "rationale": "Revised explanation after critic feedback.",
        }),
    })
    backend = FakeBackend(
        [initial, revised],
        ["REVISE", "PASS"],
    )

    result = asyncio.run(
        ExperimentPlanningAgent(backend).plan(context)
    )

    assert result == revised
    assert backend.calls == [
        "generate", "review", "revise", "review",
    ]


def test_critic_rejects(context):
    backend = FakeBackend([proposal()], ["REJECT"])

    result = asyncio.run(
        ExperimentPlanningAgent(backend).plan(context)
    )

    assert result.type == "FAILED"
    assert result.reason == "REVIEW_REJECTED"
    assert backend.calls == ["generate", "review"]


def test_revision_limit(context):
    backend = FakeBackend(
        [proposal(), proposal(), proposal()],
        ["REVISE", "REVISE", "REVISE"],
    )

    result = asyncio.run(
        ExperimentPlanningAgent(backend).plan(context)
    )

    assert result.type == "FAILED"
    assert result.reason == "REVISION_LIMIT_REACHED"
    assert backend.calls == [
        "generate", "review",
        "revise", "review",
        "revise", "review",
    ]


def test_invalid_rate_is_revised_before_critic(context):
    backend = FakeBackend(
        [proposal(rate=300), proposal(rate=100)],
        ["PASS"],
    )

    result = asyncio.run(
        ExperimentPlanningAgent(backend).plan(context)
    )

    assert result.type == "PROPOSE"
    assert result.proposal.load.rate_rps == 100

    # The invalid proposal never reaches the critic.
    assert backend.calls == [
        "generate", "revise", "review",
    ]
    assert backend.revision_critiques[0].issues


def test_supported_stop_decision_is_reviewed(context):
    context = context.model_copy(update={
        "remaining_budget": context.remaining_budget.model_copy(update={"experiments": 0}),
    })
    decision = StopResult.model_validate({
        "reason": "BUDGET_EXHAUSTED",
        "justification": {"rationale": "No experiment slots remain."},
    })
    backend = FakeBackend([decision], ["PASS"])
    result = asyncio.run(ExperimentPlanningAgent(backend).plan(context))
    assert result == decision
    assert backend.calls == ["generate", "review"]


@pytest.mark.parametrize("remaining", [
    {"experiments": 0}, {"runtime_seconds": 69}, {"cost_usd": 0},
])
def test_insufficient_budget_cannot_be_approved(context, remaining):
    context = context.model_copy(update={
        "remaining_budget": context.remaining_budget.model_copy(update=remaining),
    })
    backend = FakeBackend([proposal()], ["PASS"])
    result = asyncio.run(ExperimentPlanningAgent(backend, max_revisions=0).plan(context))
    assert result.type == "FAILED"
    assert result.reason == "REVISION_LIMIT_REACHED"
    assert result.critique.issues
    assert backend.calls == ["generate"]


def test_deadline_cancels_model_call(context):
    cancelled = []

    class SlowBackend:
        async def generate(self, context):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

    result = asyncio.run(
        ExperimentPlanningAgent(SlowBackend(), timeout_seconds=0.01).plan(context)
    )
    assert result.type == "FAILED"
    assert result.reason == "TIMEOUT"
    assert cancelled == [True]


class FakeGeminiClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self.generate_content))

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response)


@pytest.mark.parametrize("role", ["generate", "review", "revise"])
def test_gemini_backend_sends_role_inputs_and_parses_result(context, role):
    decision = proposal()
    critique = Critique(verdict="REVISE", issues=["Explain VU choice."], suggestions=["State uncertainty."])
    expected = Critique(verdict="PASS") if role == "review" else decision
    client = FakeGeminiClient([expected.model_dump_json()])
    backend = GeminiPlanningBackend(model="test-model", client=client)
    payload = {"context": context.model_dump(mode="json")}
    if role == "generate":
        result = asyncio.run(backend.generate(context))
        prompt_name = "plan"
    elif role == "review":
        result = asyncio.run(backend.review(context, decision))
        prompt_name = "critique"
        payload["decision"] = decision.model_dump(mode="json")
    else:
        result = asyncio.run(backend.revise(context, decision, critique))
        prompt_name = "revise"
        payload.update(decision=decision.model_dump(mode="json"), critique=critique.model_dump(mode="json"))
    assert result == expected
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["model"] == "test-model"
    assert call["config"]["response_mime_type"] == "application/json"
    instruction, data = call["contents"].rsplit("\n\nInput JSON data:\n", 1)
    assert instruction == backend.prompts[prompt_name]
    assert json.loads(data) == payload


@pytest.mark.parametrize("response", [
    "not json", "", None, "[]", "{}", '{"type": "PROPOSE"}',
    '{"type": "STOP", "reason": "UNKNOWN"}', '{"type": "FAILED"}',
])
def test_gemini_backend_rejects_invalid_decision(context, response):
    backend = GeminiPlanningBackend(client=FakeGeminiClient([response]))
    with pytest.raises(ValidationError):
        asyncio.run(backend.generate(context))


def test_service_and_gemini_backend_complete_a_round_without_network(context):
    decision = proposal()
    client = FakeGeminiClient([decision.model_dump_json(), Critique(verdict="PASS").model_dump_json()])
    result = asyncio.run(ExperimentPlanningAgent(GeminiPlanningBackend(client=client)).plan(context))
    assert result == decision
    assert len(client.calls) == 2


@pytest.mark.parametrize("responses", [
    ["not json"], [proposal().model_dump_json(), '{"verdict": "UNKNOWN"}'],
])
def test_invalid_planner_or_critic_output_becomes_failure(context, responses):
    backend = GeminiPlanningBackend(client=FakeGeminiClient(responses))
    result = asyncio.run(ExperimentPlanningAgent(backend).plan(context))
    assert result.type == "FAILED"
    assert result.reason == "INVALID_MODEL_OUTPUT"


class FakeAPIError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__("private credential and request details")


@pytest.mark.parametrize("role", ["generate", "review", "revise"])
def test_transient_errors_retry_each_role_and_recover(context, role, caplog):
    expected = Critique(verdict="PASS") if role == "review" else proposal()
    client = FakeGeminiClient([FakeAPIError(503), FakeAPIError(429), expected.model_dump_json()])
    delays = []

    async def no_wait(seconds):
        delays.append(seconds)

    backend = GeminiPlanningBackend(client=client, sleep=no_wait)
    if role == "generate":
        result = asyncio.run(backend.generate(context))
    elif role == "review":
        result = asyncio.run(backend.review(context, proposal()))
    else:
        result = asyncio.run(backend.revise(context, proposal(), Critique(verdict="REVISE")))
    assert result == expected
    assert len(client.calls) == 3
    assert delays == [2, 4]
    assert "http_status=503" in caplog.text
    assert "http_status=429" in caplog.text
    assert "private credential" not in caplog.text


def test_transient_failure_stops_after_two_retries(context):
    client = FakeGeminiClient([FakeAPIError(503) for _ in range(3)])
    delays = []

    async def no_wait(seconds):
        delays.append(seconds)

    backend = GeminiPlanningBackend(client=client, sleep=no_wait)
    result = asyncio.run(ExperimentPlanningAgent(backend).plan(context))
    assert result.type == "FAILED"
    assert result.reason == "MODEL_ERROR"
    assert len(client.calls) == 3
    assert delays == [2, 4]


@pytest.mark.parametrize("code", [400, 401, 403, 404])
def test_non_retryable_errors_do_not_retry(context, code):
    client = FakeGeminiClient([FakeAPIError(code)])

    async def forbidden_wait(seconds):
        raise AssertionError("Permanent errors must not back off")

    result = asyncio.run(ExperimentPlanningAgent(
        GeminiPlanningBackend(client=client, sleep=forbidden_wait),
    ).plan(context))
    assert result.reason == "MODEL_ERROR"
    assert len(client.calls) == 1


def test_total_timeout_cancels_retry_backoff(context):
    client = FakeGeminiClient([FakeAPIError(503)])
    cancelled = []

    async def blocked_wait(seconds):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    backend = GeminiPlanningBackend(client=client, sleep=blocked_wait)
    result = asyncio.run(ExperimentPlanningAgent(backend, timeout_seconds=0.02).plan(context))
    assert result.reason == "TIMEOUT"
    assert len(client.calls) == 1
    assert cancelled == [True]
