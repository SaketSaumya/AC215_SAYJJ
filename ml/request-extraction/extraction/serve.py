"""Online prediction server for the merged extraction model, in the Vertex AI custom-container contract.

Vertex AI sets AIP_STORAGE_URI (a copy of the registered model's artifacts), AIP_HTTP_PORT,
AIP_HEALTH_ROUTE and AIP_PREDICT_ROUTE. Health answers 503 until the model has loaded.

    POST /predict
    {"instances": [{"draft": {...}, "questions": [...], "message": "..."}],
     "parameters": {"max_new_tokens": 384}}
    -> {"predictions": [{"spec": {...} | null, "text": "...", "valid_json": true}],
        "seconds": 1.2}

Locally: AIP_STORAGE_URI=outputs/merged python -m extraction.serve
"""

import asyncio
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import prompts, scoring
from .train import generate

_state: dict[str, Any] = {}
_lock = threading.Lock()  # one generate() at a time: the model is not shared safely across threads


def _fetch(uri: str, dest: Path) -> Path:
    """gs:// folder -> local folder; local paths are used as they are."""
    if not uri.startswith("gs://"):
        return Path(uri)
    from google.cloud import storage

    bucket, _, prefix = uri.removeprefix("gs://").partition("/")
    prefix = prefix.rstrip("/") + "/"
    for blob in storage.Client().list_blobs(bucket, prefix=prefix):
        if blob.name.endswith("/"):
            continue
        target = dest / blob.name.removeprefix(prefix)
        target.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(str(target))
    return dest


def _load() -> None:
    try:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        start = time.perf_counter()
        path = _fetch(os.environ["AIP_STORAGE_URI"], Path(os.environ.get("MODEL_DIR", "/tmp/model")))
        cuda = torch.cuda.is_available()
        # float32 matches how the test split was scored after training.
        model = AutoModelForCausalLM.from_pretrained(path, dtype=torch.float32,
                                                     device_map="auto" if cuda else None).eval()
        _state.update(model=model, tokenizer=AutoTokenizer.from_pretrained(path),
                      device="cuda" if cuda else "cpu")
        print(f"model loaded from {os.environ['AIP_STORAGE_URI']} on {_state['device']} "
              f"in {time.perf_counter() - start:.0f}s", flush=True)
    except Exception as e:  # noqa: BLE001 - reported by /health so the deployment fails visibly
        _state["error"] = f"{type(e).__name__}: {e}"
        raise


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    threading.Thread(target=_load, daemon=True).start()  # serve /health (503) while the model loads
    yield


app = FastAPI(lifespan=_lifespan)


async def health() -> JSONResponse:
    if "error" in _state:
        return JSONResponse({"status": "error", "error": _state["error"]}, status_code=500)
    if "model" not in _state:
        return JSONResponse({"status": "loading"}, status_code=503)
    return JSONResponse({"status": "ok", "device": _state["device"]})


def _generate(conversations: list, max_new_tokens: int) -> list[str]:
    """Blocking: runs in a worker thread, and the lock keeps the model to one generation at a time."""
    with _lock:
        return generate(_state["model"], _state["tokenizer"], conversations, max_new_tokens,
                        batch_size=max(1, len(conversations)))


async def predict(request: Request) -> JSONResponse:
    if "model" not in _state:
        return JSONResponse({"error": "model not loaded"}, status_code=503)
    body = await request.json()
    instances = body.get("instances") or []
    max_new_tokens = int((body.get("parameters") or {}).get("max_new_tokens", 384))
    # Vertex AI delivers each instance with its keys sorted, which is not the order the model was trained on.
    conversations = [prompts.short_messages({"draft": prompts.in_training_order(i.get("draft", {})),
                                             "questions": i.get("questions", []), "message": i["message"]})
                     for i in instances]
    start = time.perf_counter()
    # Off the event loop: generation takes seconds, and health checks must be answered meanwhile.
    texts = await asyncio.to_thread(_generate, conversations, max_new_tokens)
    predictions = []
    for text in texts:
        spec = scoring.parse(text)
        predictions.append({"spec": spec, "text": text, "valid_json": spec is not None})
    return JSONResponse({"predictions": predictions, "seconds": round(time.perf_counter() - start, 3)})


app.add_api_route(os.environ.get("AIP_HEALTH_ROUTE", "/health"), health, methods=["GET"])
app.add_api_route(os.environ.get("AIP_PREDICT_ROUTE", "/predict"), predict, methods=["POST"])


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("AIP_HTTP_PORT", "8080")))


if __name__ == "__main__":
    main()
