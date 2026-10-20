"""Planning history built from evidence-store documents (atlas_persistence.history)."""

import pytest

from atlas_persistence.history import summarize_all, summarize_experiment

PROPOSAL = {
    "load": {
        "executor": "constant-arrival-rate",
        "rate_rps": 300,
        "duration_seconds": 60,
        "warmup_seconds": 10,
        "pre_allocated_vus": 50,
        "max_vus": 200,
    },
    "hypothesis": "latency stays within the SLO at 300 rps",
}


def _doc(**extra):
    return {"_id": "e1", "campaign_id": "c1", "iteration": 1, "status": "FINISHED", "spec": PROPOSAL, **extra}


def test_measured_experiment_summary():
    evidence = {
        "quality": {"status": "VALID"},
        "offered_rps": 300.0,
        "achieved_rps": 299.0,
        "slo_results": [
            {"slo": "p95_latency_ms", "limit": 300, "observed": 80, "status": "PASS"},
            {"slo": "max_error_rate", "limit": 0.01, "observed": 0.0, "status": "PASS"},
        ],
    }
    feedback = {"findings": ["within SLO"], "recommendations": ["narrow the interval"]}
    summary = summarize_experiment(_doc(evidence=evidence, feedback=feedback))
    assert summary.slo_passed is True and summary.quality == "VALID"
    assert summary.p95_latency_ms == 80 and summary.error_rate == 0.0
    assert summary.findings == ["within SLO"] and summary.recommendations == ["narrow the interval"]


def test_policy_rejection_is_reported_with_its_reason():
    decisions = [{"attempt": 1, "status": "REJECTED", "reason": None, "violations": ["execution.max_rps"]}]
    summary = summarize_experiment(_doc(status="FAILED", policy_decisions=decisions))
    assert summary.status == "REJECTED" and summary.rejection == "execution.max_rps"
    assert summary.slo_passed is None  # never measured


def test_documents_that_break_the_contract_are_left_out_and_order_is_by_iteration():
    bad = _doc(spec={"load": {"rate_rps": 99.5}})
    docs = [_doc(_id="e2", iteration=2), bad, _doc(_id="e1", iteration=1)]
    assert [s.experiment_id for s in summarize_all(docs)] == ["e1", "e2"]
    assert [s.experiment_id for s in summarize_all(docs, limit=1)] == ["e2"]


def test_status_codes_reach_the_planner():
    evidence = {"quality": {"status": "VALID"}, "offered_rps": 50.0, "status_codes": {"404": 1000}}
    assert summarize_experiment(_doc(evidence=evidence)).status_codes == {"404": 1000}


@pytest.mark.parametrize("known_status, expected", [("PASS", None), ("FAIL", False)])
def test_unevaluated_slo_cannot_become_an_overall_pass(known_status, expected):
    evidence = {
        "quality": {"status": "PARTIAL"},
        "slo_results": [
            {"slo": "p95_latency_ms", "limit": 300, "observed": None, "status": "NOT_EVALUATED"},
            {"slo": "max_error_rate", "limit": 0.01, "observed": 0.02, "status": known_status},
        ],
    }
    summary = summarize_experiment(_doc(evidence=evidence))
    assert summary.slo_passed is expected
    assert len(summary.slo_results) == 1  # Only numerical results fit the compact history schema.


async def test_read_only_history_query_is_campaign_scoped_and_bounded():
    from atlas_persistence.history import HistoryReader

    calls = []

    class Cursor:
        def sort(self, order):
            calls.append(("sort", order))
            return self

        def limit(self, value):
            calls.append(("limit", value))
            return self

        def max_time_ms(self, value):
            calls.append(("timeout", value))
            return self

        async def to_list(self, length):
            calls.append(("length", length))
            return [_doc()]

    class Collection:
        def find(self, query):
            calls.append(("find", query))
            return Cursor()

    rows = await HistoryReader({"experiments": Collection()}).history("c1", 5)
    assert rows[0].experiment_id == "e1"
    assert ("find", {"campaign_id": "c1"}) in calls
    assert ("limit", 5) in calls and ("length", 5) in calls and ("timeout", 2000) in calls
