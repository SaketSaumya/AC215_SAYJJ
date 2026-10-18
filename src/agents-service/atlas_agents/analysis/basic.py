"""Basic Result Analysis Agent (placeholder until Yuanke's agent lands): deterministic feedback from the latest
evidence. Same reply shape as the coordinator's draft AnalysisReply: feedback (findings, hypotheses, recommendations),
referenced_experiment_ids, uncertainties. Hypotheses are labelled unverified; nothing here is a confirmed cause.
"""

from typing import Any


def analyze(request: dict[str, Any]) -> dict[str, Any]:
    evidence = request.get("latest_evidence") or {}
    slo_results = evidence.get("slo_results") or []
    offered, achieved = evidence.get("offered_rps"), evidence.get("achieved_rps")
    quality = (evidence.get("quality") or {}).get("status")
    failed = [r for r in slo_results if r.get("status") == "FAIL"]

    findings: list[str] = []
    if offered is not None:
        verdict = "beyond" if failed else "within"
        findings.append(f"At {offered:g} rps offered ({achieved or 0:g} achieved) the service is {verdict} its SLO.")
    for r in slo_results:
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
        recommendations.append("The load generator fell short of the offered rate; treat this measurement with care.")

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
