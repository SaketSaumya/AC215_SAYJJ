"""End-to-end smoke test through the frontend: browser entry point → nginx/Vite proxy → coordinator → PostgreSQL +
MongoDB. Standard library only.

    python scripts/smoke_e2e.py                         # one QuickPizza capacity campaign through http://localhost:3000
    python scripts/smoke_e2e.py --workload root         # GET / instead of POST /api/pizza (holds up to max_rps)
    python scripts/smoke_e2e.py --check <campaign_id>   # after `docker compose restart coordinator`: still there?
    python scripts/smoke_e2e.py --base http://localhost:9000   # straight at the coordinator, no frontend

With the real agents and harness each round deploys QuickPizza and runs k6 (about 25-30 s per round), so a campaign
takes a few minutes; with ATLAS_STUB_SERVICES=agents,harness it takes seconds.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

QUICKPIZZA = {
    "type": "docker_image",
    "image": "ghcr.io/grafana/quickpizza-local:latest",
    "port": 3333,
    "health_path": "/",
}
WORKLOADS = {
    # QuickPizza's recommendation endpoint; the token is QuickPizza's public demo token, not a secret
    "pizza": {
        "method": "POST",
        "path": "/api/pizza",
        "headers": {"Content-Type": "application/json", "Authorization": "token abcdef0123456789"},
        "body": {
            "maxCaloriesPerSlice": 1000,
            "mustBeVegetarian": False,
            "excludedIngredients": [],
            "excludedTools": [],
            "maxNumberOfToppings": 5,
            "minNumberOfToppings": 2,
        },
    },
    "root": {"method": "GET", "path": "/"},
}
INTENT = "Find the capacity of quickpizza with p95 under 300 ms and errors under 1%"


class Smoke:
    def __init__(self, base: str, workload: str = "pizza", timeout: float = 900) -> None:
        self.base = base.rstrip("/")
        self.workload = workload
        self.timeout = timeout
        self.failures = 0

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read().decode()
                status = response.status
        except urllib.error.HTTPError as exc:
            raw, status = exc.read().decode(), exc.code
        try:
            return status, json.loads(raw)
        except json.JSONDecodeError:
            return status, raw

    def check(self, label: str, ok: bool, detail: object = "") -> None:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}{f'  ({detail})' if detail != '' else ''}")
        if not ok:
            self.failures += 1

    def wait(self, campaign_id: str, done, timeout: float) -> dict:
        start, last = time.time(), None
        while True:
            _, detail = self.call("GET", f"/api/v1/campaigns/{campaign_id}")
            if done(detail) or detail.get("status") != "ACTIVE" or time.time() > start + timeout:
                return detail
            progress = (detail.get("phase"), detail.get("iteration"))
            if progress != last:
                print(f"        {time.time() - start:5.0f}s  {progress[0]}  round {progress[1]}", flush=True)
                last = progress
            time.sleep(2)

    def run(self) -> str | None:
        print(f"ATLAS smoke test against {self.base}")
        status, page = self.call("GET", "/")
        self.check("frontend page is served", status == 200 and isinstance(page, str) and 'id="root"' in page, status)
        status, ready = self.call("GET", "/readyz")
        self.check("coordinator reachable through the proxy", status == 200, ready)
        _, targets = self.call("GET", "/api/v1/targets")
        items = targets.get("items", []) if isinstance(targets, dict) else []
        self.check("approved targets listed (targets table)", any(t.get("id") == "quickpizza" for t in items))

        draft = {"target": QUICKPIZZA, "specs": [{"workload": WORKLOADS[self.workload]}]}
        status, created = self.call("POST", "/api/v1/campaigns", {"intent": INTENT, "spec": draft})
        self.check("campaign created", status == 202, status)
        if status != 202:
            return None
        campaign_id = created["id"]
        detail = self.wait(campaign_id, lambda d: d.get("phase") in ("AWAITING_APPROVAL", "NEEDS_INPUT"), 300)
        understood = detail.get("phase") == "AWAITING_APPROVAL"
        self.check(
            "request understood and validated", understood, detail.get("pending_questions") or detail.get("phase")
        )
        if not understood:
            return campaign_id
        status, _ = self.call(
            "POST", f"/api/v1/campaigns/{campaign_id}/approve", {"spec_version": detail.get("spec_version")}
        )
        self.check("plan approved", status == 200, status)
        detail = self.wait(campaign_id, lambda d: d.get("status") != "ACTIVE", self.timeout)
        self.check(
            "campaign finished", detail.get("status") == "FINISHED", detail.get("last_error") or detail.get("status")
        )
        self.check(
            "capacity estimated", bool(detail.get("headline")), f"{detail.get('stop_reason')}: {detail.get('headline')}"
        )
        self.verify(campaign_id)
        return campaign_id

    def verify(self, campaign_id: str) -> None:
        status, report = self.call("GET", f"/api/v1/campaigns/{campaign_id}/report")
        self.check(
            "final report stored",
            status == 200 and isinstance(report, dict),
            report.get("stop_reason") if isinstance(report, dict) else status,
        )
        _, history = self.call("GET", f"/api/v1/campaigns/{campaign_id}/history")
        rates = [h.get("offered_rps") for h in history] if isinstance(history, list) else []
        self.check("planner history served (evidence store)", len(rates) >= 3, rates)
        _, events = self.call("GET", f"/api/v1/campaigns/{campaign_id}/events")
        count = len(events.get("items", [])) if isinstance(events, dict) else 0
        self.check("event log stored", count > 20, f"{count} events")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:3000", help="frontend (or coordinator) base URL")
    parser.add_argument("--check", metavar="CAMPAIGN_ID", help="only verify a campaign that already ran")
    parser.add_argument("--workload", choices=sorted(WORKLOADS), default="pizza", help="QuickPizza request to load")
    parser.add_argument("--timeout", type=float, default=900, help="seconds to wait for the campaign to finish")
    args = parser.parse_args()
    smoke = Smoke(args.base, args.workload, args.timeout)
    if args.check:
        print(f"Checking campaign {args.check} at {smoke.base}")
        _, detail = smoke.call("GET", f"/api/v1/campaigns/{args.check}")
        smoke.check("campaign still exists", isinstance(detail, dict) and detail.get("id") == args.check)
        smoke.verify(args.check)
    else:
        campaign_id = smoke.run()
        if campaign_id:
            print(f"\ncampaign {campaign_id}: open {smoke.base}/#/campaigns/{campaign_id}")
    print("OK" if smoke.failures == 0 else f"{smoke.failures} check(s) failed")
    sys.exit(1 if smoke.failures else 0)


if __name__ == "__main__":
    main()
