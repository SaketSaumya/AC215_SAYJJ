"""Render execution data into a k6 script without side effects."""

import json
from urllib.parse import urlsplit

from atlas_contracts.execution import ExecutionInput

from .flow_script import render_flow_script


def render_script(request: ExecutionInput) -> str:
    # Validate again in case a caller used unchecked model_copy updates.
    request = ExecutionInput.model_validate_json(
        request.model_dump_json()
    )

    if request.experiment_spec.load.executor == "per-vu-iterations":
        return render_flow_script(request)

    workload = request.campaign_spec.workload
    load = request.experiment_spec.load
    endpoint = request.deployment.service_endpoint

    if not endpoint:
        raise ValueError("A deployment service_endpoint is required")

    parsed = urlsplit(endpoint)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Expected an HTTP service origin")

    path = workload.path
    if (
        not path.startswith("/")
        or path.startswith("//")
        or "\\" in path
        or "#" in path
        or any(c.isspace() or ord(c) < 32 for c in path)
    ):
        raise ValueError("Expected a relative request path")

    body = workload.body
    if body is not None and not isinstance(body, str):
        content_type = next(
            (
                value
                for name, value in workload.headers.items()
                if name.lower() == "content-type"
            ),
            "",
        )
        if content_type.split(";")[0].strip().lower() != "application/json":
            raise ValueError(
                "Structured bodies require Content-Type: application/json"
            )
        body = json.dumps(body, ensure_ascii=True, allow_nan=False)

    options = {
        "discardResponseBodies": True,
        "maxRedirects": 0,
        "summaryTrendStats": [
            "avg", "min", "med", "max", "p(90)", "p(95)", "p(99)",
        ],
        "scenarios": {
            "experiment": {
                "executor": "constant-arrival-rate",
                "rate": load.rate_rps,
                "timeUnit": "1s",
                "duration": f"{load.total_duration_seconds}s",
                "preAllocatedVUs": load.pre_allocated_vus,
                "maxVUs": load.max_vus,
                "gracefulStop": "0s",
            },
        },
    }

    config = {
        "url": endpoint.rstrip("/") + path,
        "method": workload.method.value,
        "headers": workload.headers,
        "body": body,
        "warmup_ms": load.warmup_seconds * 1000,
        "request_timeout": f"{min(10, load.total_duration_seconds)}s",
    }

    return (
        "import http from 'k6/http';\n"
        "import exec from 'k6/execution';\n\n"
        f"export const options = {json.dumps(options, ensure_ascii=True)};\n"
        f"const config = {json.dumps(config, ensure_ascii=True)};\n"
        """
export default function () {
    const elapsed = Date.now() - exec.scenario.startTime;
    const phase = elapsed < config.warmup_ms
        ? 'warmup'
        : 'measurement';

    http.request(
        config.method,
        config.url,
        config.body,
        {
            headers: config.headers,
            redirects: 0,
            timeout: config.request_timeout,
            tags: { phase: phase },
        }
    );
}
"""
    )
