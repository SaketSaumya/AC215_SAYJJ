"""The prediction server's request handling, with generation replaced by a stub (no torch, no weights)."""

import asyncio
import json
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from extraction import serve  # noqa: E402

GENERATION_SECONDS = 0.3
BODY = {"instances": [{"draft": {"specs": [], "target": {"type": "endpoint", "url": "http://a"}},
                       "questions": [], "message": "keep errors under 2%"}]}


@pytest.fixture
def model(monkeypatch):
    """A loaded 'model' whose generation blocks its thread, as real inference does."""
    seen = {"active": 0, "peak": 0, "conversations": []}

    def generate(_model, _tokenizer, conversations, max_new_tokens, batch_size):
        seen["active"] += 1
        seen["peak"] = max(seen["peak"], seen["active"])
        seen["conversations"] += conversations
        time.sleep(GENERATION_SECONDS)
        seen["active"] -= 1
        return ['{"target": {"type": "endpoint"}, "specs": []}'] * len(conversations)

    monkeypatch.setattr(serve, "generate", generate)
    for key in ("model", "tokenizer"):
        monkeypatch.setitem(serve._state, key, object())
    monkeypatch.setitem(serve._state, "device", "cpu")
    return seen


def _run(scenario):
    async def main():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=serve.app), base_url="http://test") as client:
            return await scenario(client)

    return asyncio.run(main())


def test_health_answers_while_a_prediction_is_generating(model):
    async def scenario(client):
        started = time.perf_counter()
        prediction = asyncio.create_task(client.post("/predict", json=BODY))
        await asyncio.sleep(0.02)  # the prediction is now inside generate()
        health = await client.get("/health")
        health_after = time.perf_counter() - started
        return health, health_after, await prediction, time.perf_counter() - started

    health, health_after, prediction, total = _run(scenario)
    assert health.status_code == 200 and health.json() == {"status": "ok", "device": "cpu"}
    # A blocked event loop would hold the probe until generation ends.
    assert health_after < GENERATION_SECONDS / 2, f"health waited {health_after:.3f}s behind the prediction"
    assert prediction.status_code == 200 and total >= GENERATION_SECONDS


def test_concurrent_predictions_use_the_model_one_at_a_time(model):
    async def scenario(client):
        started = time.perf_counter()
        responses = await asyncio.gather(*(client.post("/predict", json=BODY) for _ in range(3)))
        return responses, time.perf_counter() - started

    responses, total = _run(scenario)
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert model["peak"] == 1 and total >= 3 * GENERATION_SECONDS


def test_prediction_reply_and_restored_draft_order(model):
    response = _run(lambda client: client.post("/predict", json=BODY))
    body = response.json()
    assert body["predictions"] == [{"spec": {"target": {"type": "endpoint"}, "specs": []},
                                    "text": '{"target": {"type": "endpoint"}, "specs": []}', "valid_json": True}]
    assert body["seconds"] >= GENERATION_SECONDS
    # The request arrived with sorted keys (specs before target); the prompt has the training order.
    prompt = model["conversations"][0][-1]["content"]
    assert json.dumps({"target": {"type": "endpoint", "url": "http://a"}, "specs": []}) in prompt


def test_routes_report_a_model_that_is_not_loaded(monkeypatch):
    monkeypatch.setattr(serve, "_state", {})
    health, prediction = _run(lambda client: asyncio.gather(client.get("/health"), client.post("/predict", json=BODY)))
    assert health.status_code == 503 and health.json() == {"status": "loading"}
    assert prediction.status_code == 503 and prediction.json() == {"error": "model not loaded"}
