"""Bounded real-service sample; run only against the isolated evaluation Compose stack."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from smoke_live import LiveSmoke, execute

CATALOG = [
    ("quickpizza", "https://github.com/grafana/quickpizza", {
        "type": "docker_image",
        "image": "ghcr.io/grafana/quickpizza-local@sha256:"
                 "29dbf276f9d7f82a20c250f8bfcf6e482491118c8a8a6db7cc6fe163e59a9b79",
        "port": 3333,
        "health_path": "/",
    }),
    ("go-httpbin", "https://github.com/mccutchen/go-httpbin", {
        "type": "docker_image",
        "image": "mccutchen/go-httpbin@sha256:24528cf5229d0b70065ac27e6c9e4d96f5452a84a3ce4433e56573c18d96827a",
        "port": 8080,
        "health_path": "/",
    }),
    ("whoami", "https://github.com/traefik/whoami", {
        "type": "docker_image",
        "git": {"url": "https://github.com/traefik/whoami", "ref": "7e57190724ca7c0a74aa7f878b6cefe13b11994f"},
        "port": 80, "health_path": "/",
    }),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New evidence directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    document = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "source_note": "Evaluation tooling may be uncommitted; see the enclosing evidence commit.",
        "environment": "isolated local Docker Compose; real services, template/rules agents, real k6",
        "limits_per_campaign": {"rps": 10, "experiments": 1, "runtime_seconds": 30, "budget_usd": 0.10},
        "metric": "completed verified campaigns / attempted catalog campaigns; not AI accuracy or capacity",
        "results": results,
    }
    for name, repository, target in CATALOG:
        started = time.monotonic()
        smoke = LiveSmoke("http://localhost:3100", "http://localhost:19100", "rules", 300, target=target)
        failed = execute(smoke, args.output / f"{name}.xml")
        row = {"name": name, "repository": repository, "target": target, "passed": not bool(failed),
               "campaign_id": smoke.campaign_id, "elapsed_seconds": round(time.monotonic() - started, 2)}
        if smoke.campaign_id:
            try:
                report_name = f"{name}-report.json"
                (args.output / report_name).write_text(json.dumps(smoke.get("/report"), indent=2) + "\n")
                row["report_file"] = report_name
                detail = smoke.get("")
                row["campaign_status"] = detail.get("status")
                row["experiments"] = [{
                    "status": e.get("status"), "evidence": e.get("evidence"),
                    "analysis_status": (e.get("analysis") or {}).get("status"),
                } for e in smoke.get("/experiments")]
                row["deployments_cleaned"] = all(d.get("cleaned") for d in smoke.get("/deployments"))
            except Exception as exc:
                row["evidence_collection_error"] = type(exc).__name__
                row["passed"] = False
        results.append(row)
        document["attempted"] = len(results)
        document["passed"] = sum(r["passed"] for r in results)
        document["completion_percentage"] = round(100 * document["passed"] / len(results), 2)
        (args.output / "results.json").write_text(json.dumps(document, indent=2) + "\n")
    print(json.dumps({k: document[k] for k in ("attempted", "passed", "completion_percentage")}))
    return int(document["passed"] != document["attempted"])


if __name__ == "__main__":
    raise SystemExit(main())
