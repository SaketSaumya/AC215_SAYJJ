"""Basic Result Analysis Agent (placeholder until Yuanke's agent lands): deterministic feedback from the latest
evidence. Same reply shape as the coordinator's draft AnalysisReply: feedback (findings, hypotheses, recommendations),
referenced_experiment_ids, uncertainties. Hypotheses are labelled unverified; nothing here is a confirmed cause.
"""

from typing import Any

from atlas_agents.runtime.rules import DEFAULT_HINT, REJECTION_HINTS, rejected_request


def analyze(request: dict[str, Any]) -> dict[str, Any]:
    evidence = request.get("latest_evidence") or {}
    slo_results = evidence.get("slo_results") or []
    offered, achieved = evidence.get("offered_rps"), evidence.get("achieved_rps")
    quality = (evidence.get("quality") or {}).get("status")
    failed = [r for r in slo_results if r.get("status") == "FAIL"]

    findings: list[str] = []
    if offered is not None:
        # Preserve mainline's delivery/quality guard as well as explicit unknown
        # SLOs: neither incomplete delivery nor a missing metric proves success.
        if failed:
            verdict = "beyond its evaluated SLO limits"
        elif slo_results and all(r.get("status") == "PASS" for r in slo_results):
            verdict = "within its SLO"
        else:
            # No failures does not prove success when a required metric is missing.
            verdict = "not fully evaluated against its SLO"
        if quality != "VALID" or (achieved is not None and achieved < 0.9 * offered):
            findings.append(
                f"Requested {offered:g} rps; measured {achieved or 0:g} rps. The service is not fully evaluated "
                "against its SLO. Incomplete evidence does not establish performance at the requested rate."
            )
        else:
            findings.append(f"At {offered:g} rps offered ({achieved or 0:g} achieved) the service is {verdict}.")
    for r in slo_results:
        if r.get("status") == "NOT_EVALUATED" or r.get("observed") is None:
            findings.append(f"{r.get('slo')}: not evaluated because measurement evidence is unavailable.")
            continue
        findings.append(
            f"{r.get('slo')}: observed {r.get('observed'):g} against a limit of {r.get('limit'):g} ({r.get('status')})."
        )

    hypotheses: list[str] = []
    if failed and offered and achieved is not None and achieved < 0.9 * offered:
        hypotheses.append(
            "Throughput stopped scaling with load: likely saturation of CPU or a worker pool (unverified)."
        )
    elif failed:
        hypotheses.append("Latency grows faster than load near this rate: a queueing knee (unverified).")

    recommendations = ["Narrow the interval between the highest passing and the lowest failing rate."]
    if quality == "PARTIAL":
        recommendations.append(
            "The measurement is incomplete or fell short of the offered rate; review its quality issues."
        )

    codes = evidence.get("status_codes") or {}
    if any(not code.startswith("2") for code in codes):
        findings.append("Responses by HTTP status: " + ", ".join(f"{code} × {n}" for code, n in codes.items()) + ".")
    if (rejected := rejected_request(codes)) is not None:  # the request is wrong: SLO results say nothing about load
        code, share = rejected
        workload = (request.get("campaign_spec") or {}).get("workload") or {}
        check, hypothesis = REJECTION_HINTS.get(code, DEFAULT_HINT)
        findings.insert(
            0,
            f"The service answered {share:.0%} of requests to {workload.get('method')} {workload.get('path')} with "
            f"HTTP {code}: it rejects the request itself, so these SLO results say nothing about capacity.",
        )
        hypotheses = [f"{hypothesis} (unverified)"]
        recommendations = [f"Check {check} against the service's API, then start a new test."]

    uncertainties = ["Single run per load level; run-to-run noise is not measured."]
    if quality and quality != "VALID":
        uncertainties.append(f"Evidence quality is {quality}.")
    experiment_id = evidence.get("experiment_id")
    return {
        "feedback": {"findings": findings, "hypotheses": hypotheses, "recommendations": recommendations},
        "referenced_experiment_ids": [experiment_id] if experiment_id else [],
        "uncertainties": uncertainties,
        "usage": [{"agent": "analysis", "model": "rules", "input_tokens": 0, "output_tokens": 0}],
    }
