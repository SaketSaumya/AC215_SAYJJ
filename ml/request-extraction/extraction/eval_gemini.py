"""Evaluate the production extractor (Gemini with extract.md) on the test split and log it to W&B.

Same prompt and generation settings as GeminiLLM in request_understanding/agent.py, so the W&B run
shows what ATLAS does today, next to the small base and fine-tuned models.

    python -m extraction.eval_gemini --data data --group extraction-v1
"""

import argparse
import asyncio
import os
import time
from pathlib import Path

from . import evaluate, prompts, scoring

DEFAULT_MODEL = "gemini-3.1-flash-lite"  # the agents service default
RETRYABLE_CODES = {429, 503}


async def answer(client, model: str, prompt: str, gate: asyncio.Semaphore, spacing: float) -> str:
    async with gate:
        for attempt in range(6):
            try:
                response = await client.aio.models.generate_content(
                    model=model, contents=prompt,
                    config={"response_mime_type": "application/json", "temperature": 0.1})
                await asyncio.sleep(spacing)  # stay under the free-tier requests-per-minute limit
                return response.text or ""
            except Exception as e:  # noqa: BLE001 - rate limits are retried, other errors become a miss
                if getattr(e, "code", None) not in RETRYABLE_CODES or attempt == 5:
                    return f"ERROR: {type(e).__name__}: {e}"
                await asyncio.sleep(min(60, 4 * 2 ** attempt))
    return ""


def answered_metrics(rows, texts) -> dict[str, float]:
    """The same metrics without requests the API failed (503 overload): model quality, not availability."""
    kept = [(r, t) for r, t in zip(rows, texts) if not t.startswith("ERROR:")]
    scores = evaluate.score_rows([r for r, _ in kept], [t for _, t in kept])
    return {f"answered/{k}": v for k, v in scoring.aggregate(scores).items()} | {"answered/examples": len(kept)}


async def run_all(rows, model: str, concurrency: int, spacing: float) -> list[str]:
    from google import genai

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    gate = asyncio.Semaphore(concurrency)
    tasks = [answer(client, model, prompts.production_prompt(r), gate, spacing) for r in rows]
    texts: list[str] = []
    for i in range(0, len(tasks), 25):
        texts += await asyncio.gather(*tasks[i:i + 25])
        print(f"  answered {len(texts)}/{len(tasks)}", flush=True)
    return texts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--model", default=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL))
    parser.add_argument("--group", default="extraction-v1")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--spacing", type=float, default=4.0, help="seconds each worker waits between calls")
    parser.add_argument("--entity", default="saumya_saket-brown-university")
    parser.add_argument("--project", default="atlas-request-extraction")
    args = parser.parse_args()

    import wandb

    rows = evaluate.read_jsonl(args.data / "test.jsonl")[:args.limit]
    run = wandb.init(entity=args.entity, project=args.project, group=args.group, job_type="eval",
                     name=f"{args.model}-production", tags=["gemini", "baseline"],
                     config={"variant": "gemini-production-prompt", "model": args.model,
                             "temperature": 0.1, "test_examples": len(rows)})
    start = time.perf_counter()
    texts = asyncio.run(run_all(rows, args.model, args.concurrency, args.spacing))
    seconds = time.perf_counter() - start
    errors = sum(t.startswith("ERROR:") for t in texts)
    run.summary["test/api_errors"] = errors
    metrics = evaluate.log_to_wandb(run, rows, texts, seconds)
    run.summary.update(answered_metrics(rows, texts))
    # Wall time includes the free-tier pacing, so it is not the model's latency.
    run.summary["test/seconds_per_request_note"] = "includes rate-limit pacing"
    print({k: v for k, v in metrics.items() if k.startswith("test/")}, f"api_errors={errors}")
    run.finish()


if __name__ == "__main__":
    main()
