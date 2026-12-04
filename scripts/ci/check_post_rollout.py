"""Wait a bounded time for frontend proxy health, keeping production identity checks strict."""

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import time


class UnsafeProduction(ValueError):
    """A reachable service reports an unsafe production configuration."""


def verify(health, ready):
    if not isinstance(health, dict) or not isinstance(ready, dict):
        raise ValueError("Health/readiness responses must be objects")
    if ready.get("auth_mode") != "google":
        raise UnsafeProduction("Post-rollout Google sign-in check failed")
    if ready.get("stubbed_services") != []:
        raise UnsafeProduction("Post-rollout check found stubbed or unspecified production services")
    if health.get("status") != "ok" or ready.get("status") != "ready":
        raise ValueError("Frontend proxy is not healthy/ready yet")


def wait_for_frontend(proxy, reports, timeout=60, interval=3):
    if not math.isfinite(timeout) or not math.isfinite(interval) or timeout <= 0 or interval <= 0:
        raise ValueError("Post-rollout timeout and interval must be finite and positive")
    reports.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    deadline = started + min(timeout, float(os.getenv("ATLAS_DEPLOY_DEADLINE", "inf")) - time.time())
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        try:
            payloads = {}
            for endpoint, filename in (("healthz", "post-health.json"), ("readyz", "post-ready.json")):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Post-rollout deadline reached")
                result = subprocess.run(
                    ["kubectl", f"--request-timeout={max(1, math.ceil(min(20, remaining)))}s",
                     "get", "--raw", f"{proxy}/{endpoint}"],
                    capture_output=True, text=True, check=True, timeout=min(20, remaining),
                )
                (reports / filename).write_text(result.stdout)
                payloads[endpoint] = json.loads(result.stdout)
            verify(payloads["healthz"], payloads["readyz"])
        except (ValueError, OSError, subprocess.SubprocessError, TimeoutError) as exc:
            # Keep every attempt for CI evidence; never accept an earlier successful response.
            error = type(exc).__name__
            permanent = isinstance(exc, (UnsafeProduction, OSError))
            if isinstance(exc, subprocess.CalledProcessError):
                message = (exc.stderr or "").lower()
                permanent = any(word in message for word in (
                    "forbidden", "unauthorized", "notfound", "not found", "badrequest",
                    "permission denied", "401", "403", "404"))
                retryable = any(word in message for word in (
                    "timeout", "timed out", "connection reset", "connection refused", "unexpected eof",
                    "temporarily unavailable", "serviceunavailable", "too many requests", "toomanyrequests",
                    "429", "500", "502", "503", "504"))
                permanent = permanent or not retryable
            record = {"attempt": attempt, "elapsed_seconds": round(time.monotonic() - started, 3),
                      "result": "failed", "error": error}
            with (reports / "post-check-attempts.jsonl").open("a") as output:
                output.write(json.dumps(record) + "\n")
            if permanent:
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            print(f"Post-rollout check attempt {attempt} failed; retrying: {error}", flush=True)
            time.sleep(min(interval, remaining))
        else:
            with (reports / "post-check-attempts.jsonl").open("a") as output:
                output.write(json.dumps({"attempt": attempt, "result": "success"}) + "\n")
            print(f"Post-rollout health/sign-in checks passed on attempt {attempt}")
            return
    raise TimeoutError(f"Post-rollout checks did not pass within {timeout:g} seconds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy", required=True)
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--interval", type=float, default=3)
    args = parser.parse_args()
    try:
        wait_for_frontend(args.proxy, args.reports, args.timeout, args.interval)
    except (ValueError, OSError, TimeoutError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Post-rollout checks failed: {type(exc).__name__}") from None


if __name__ == "__main__":
    main()
