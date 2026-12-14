"""One bounded campaign through real services; optionally require all four Gemini agents.

Run against a disposable Compose stack. Produces a JUnit result even on failure.
The caller controls credentials; this script never reads or prints them.
"""

import argparse
from copy import deepcopy
from pathlib import Path
import time
import xml.etree.ElementTree as ET

from smoke_e2e import QUICKPIZZA, Smoke

INTENT = (
    "Characterize QuickPizza performance at 10 requests per second using GET /, "
    "with p95 below 1000 ms and errors below 5%. Run exactly one experiment, "
    "at most 30 seconds including warmup, with a 0.10 USD campaign budget."
)
SPEC = {
    "target": QUICKPIZZA,
    "total_budget_usd": 0.10,
    "specs": [{
        "objective": {"type": "performance_characterization"},
        "slo": {"p95_latency_ms": 1000, "max_error_rate": 0.05},
        "workload": {"method": "GET", "path": "/", "target_rps": 10},
        "constraints": {
            "budget": {"max_experiments": 1, "max_total_runtime_sec": 30, "max_cost_usd": 0.10},
            "execution": {"max_rps": 10, "max_concurrency": 10, "max_experiment_duration_sec": 30},
        },
    }],
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class LiveSmoke(Smoke):
    def __init__(self, base: str, agents_base: str, mode: str, timeout: float = 900, *, target=None):
        super().__init__(base, timeout=timeout)
        self.agents = Smoke(agents_base)
        self.mode = mode
        self.campaign_id = None
        self.target = deepcopy(QUICKPIZZA if target is None else target)
        self.spec = deepcopy(SPEC)
        self.spec["target"] = self.target
        self.intent = INTENT if target is None else INTENT.replace("QuickPizza", "the supplied service")

    def get(self, suffix: str):
        status, data = self.call("GET", f"/api/v1/campaigns/{self.campaign_id}{suffix}")
        require(status == 200, f"GET {suffix or 'campaign'} returned {status}")
        return data

    def preflight(self):
        status, page = self.call("GET", "/")
        require(status == 200 and isinstance(page, str) and 'id="root"' in page, "Frontend not served")
        status, ready = self.call("GET", "/readyz")
        require(status == 200 and ready.get("stubbed_services") == [], "Coordinator must use real services")
        status, ready = self.agents.call("GET", "/readyz")
        require(status == 200, "Agents are not ready")
        modes = ready.get("agents", {})
        for name in ("request_understanding", "planning", "provisioning", "analysis"):
            expected = "template" if name == "provisioning" and self.mode == "rules" else self.mode
            require(modes.get(name) == expected, f"{name} must use {expected}; got {modes.get(name)}")
        require(ready.get("analysis_history") == "mongodb", "Analysis must read persisted MongoDB evidence")

    def poll(self, approved=False):
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            detail = self.get("")
            if detail.get("status") != "ACTIVE":
                return detail
            if not approved and detail.get("phase") in ("AWAITING_APPROVAL", "NEEDS_INPUT"):
                return detail
            time.sleep(2)
        raise TimeoutError("Campaign did not reach the expected state before the timeout")

    def verify(self, campaign_id):
        experiments = self.get("/experiments")
        require(len(experiments) == 1, "Expected exactly one real experiment")
        experiment = experiments[0]
        require(experiment.get("status") == "FINISHED", "Experiment did not finish")
        runs = experiment.get("runs", [])
        require(any(r.get("status") == "SUCCEEDED"
                    and (r.get("result") or {}).get("artifacts", {}).get("raw_metrics") for r in runs),
                "No successful k6 run with a raw metrics artifact")
        evidence = experiment.get("evidence") or {}
        require((evidence.get("quality") or {}).get("status") == "VALID", "k6 evidence is not valid")
        require(evidence.get("requests", 0) > 0 and evidence.get("achieved_rps", 0) > 0,
                "No measured HTTP requests")
        analysis = experiment.get("analysis") or {}
        require(analysis.get("status") == "SUCCEEDED" and analysis.get("mode") == self.mode,
                "Analysis failed, skipped, or used a fallback")
        if self.mode == "gemini":
            require(bool(analysis.get("usage")), "No Gemini analysis usage recorded")
        require(bool(self.get("/history")), "Planner evidence history was not persisted")
        require(bool(self.get("/report")), "Final report was not persisted")
        deployments = self.get("/deployments")
        require(bool(deployments) and all(d.get("cleaned") for d in deployments),
                "Target deployments were not cleaned up")

    def run(self):
        self.preflight()
        status, created = self.call("POST", "/api/v1/campaigns", {"intent": self.intent, "spec": self.spec})
        require(status == 202, f"Campaign creation returned {status}")
        self.campaign_id = created["id"]
        print(f"Campaign {self.campaign_id}: {self.mode} agents, real harness and k6", flush=True)
        detail = self.poll()
        require(detail.get("phase") == "AWAITING_APPROVAL", "Request did not produce an approvable plan")
        # Do not authorize a model-expanded workload, budget or additional campaign.
        specs = detail.get("specs", [])
        require(len(specs) == 1, "Expected one campaign spec")
        spec = specs[0]
        require(spec.get("target") == self.target or all(
            spec.get("target", {}).get(k) == v for k, v in self.target.items()), "Unexpected target")
        require(spec.get("constraints") == self.spec["specs"][0]["constraints"], "Campaign limits changed")
        require(spec.get("workload", {}).get("target_rps") == 10, "Unexpected load")
        status, _ = self.call("POST", f"/api/v1/campaigns/{self.campaign_id}/approve",
                              {"spec_version": detail["spec_version"]})
        require(status == 200, f"Approval returned {status}")
        detail = self.poll(approved=True)
        require(detail.get("status") == "FINISHED", f"Campaign ended with {detail.get('status')}")
        self.verify(self.campaign_id)

    def cleanup(self):
        if self.campaign_id and self.get("").get("status") == "ACTIVE":
            status, _ = self.call("POST", f"/api/v1/campaigns/{self.campaign_id}/stop",
                                  {"reason": "CI smoke test cleanup"})
            require(status == 202, "Could not stop test campaign")
            self.timeout = 60
            detail = self.poll(approved=True)
            require(detail.get("status") != "ACTIVE", "Test campaign cleanup timed out")


def execute(smoke, report: Path) -> int:
    start = time.monotonic()
    failures = []
    try:
        smoke.run()
    except Exception as exc:
        # Do not copy HTTP response bodies, model output or credentials into artifacts.
        failures.append(f"{type(exc).__name__}: {exc}" if isinstance(exc, (AssertionError, TimeoutError))
                        else type(exc).__name__)
    finally:
        try:
            smoke.cleanup()
        except Exception as exc:
            failures.append(f"Cleanup failed: {type(exc).__name__}")
    suite = ET.Element("testsuite", name="live-campaign", tests="1", failures=str(int(bool(failures))))
    case = ET.SubElement(suite, "testcase", classname="system", name=f"{smoke.mode}-campaign",
                         time=f"{time.monotonic() - start:.3f}")
    if failures:
        ET.SubElement(case, "failure", message="; ".join(failures)).text = "\n".join(failures)
    report.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(report, encoding="utf-8", xml_declaration=True)
    print("; ".join(failures) if failures else "PASS: real campaign, k6 evidence, analysis, report and cleanup")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:3000")
    parser.add_argument("--agents-base", default="http://localhost:9100")
    parser.add_argument("--agent-mode", choices=("gemini", "rules"), default="gemini")
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--report", type=Path, default=Path("reports/live-ai.xml"))
    args = parser.parse_args()
    raise SystemExit(execute(LiveSmoke(args.base, args.agents_base, args.agent_mode, args.timeout), args.report))


if __name__ == "__main__":
    main()
