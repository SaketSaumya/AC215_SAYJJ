"""Print scoped Logs Explorer filters or read Cloud Logging through gcloud.

Standard library only; run in Cloud Shell or with an authenticated local gcloud.
No credentials, cluster settings or application workloads are changed.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

SERVICES = {
    "coordinator": "atlas-coordinator-",
    "agents": "atlas-agents-",
    "harness": "atlas-harness-",
    "frontend": "atlas-frontend-",
    "postgres": "postgres-",
    "mongo": "mongo-",
    "smoke": "atlas-logging-smoke-",
}


def build_filter(
    *,
    project="atlas-513600",
    location="us-east1",
    cluster="atlas-dev-cluster",
    namespace="atlas",
    service=None,
    errors=False,
    campaign_id=None,
    verification_id=None,
):
    # JSON string literals also escape quotes, slashes and newlines in the
    # Logging query language. Never interpolate a caller's raw filter fragment.
    literal = json.dumps
    terms = ['resource.type="k8s_container"']
    for field, value in (
        ("project_id", project),
        ("location", location),
        ("cluster_name", cluster),
        ("namespace_name", namespace),
    ):
        terms.append(f"resource.labels.{field}={literal(value)}")
    if service:
        if service not in SERVICES:
            raise ValueError("Unknown service")
        terms.append(f"resource.labels.pod_name=~{literal('^' + SERVICES[service])}")
    if errors:
        terms.append('(severity>=ERROR OR textPayload=~"(?i)(\\\\bERROR\\\\b|\\\\bCRITICAL\\\\b|Traceback)")')
    if campaign_id:
        terms.append(f"(jsonPayload.campaign_id={literal(campaign_id)} OR textPayload:{literal(campaign_id)})")
    if verification_id:
        terms.append(f"jsonPayload.verification_id={literal(verification_id)}")
    return "\n".join(terms)


def read_logs(query, *, project, freshness, limit):
    result = subprocess.run(
        [
            "gcloud",
            "logging",
            "read",
            query,
            "--project=" + project,
            "--freshness=" + freshness,
            "--limit=" + str(limit),
            "--order=desc",
            "--format=json",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(
            "Cloud Logging query failed. Check gcloud login, project, Logging access and CLI error:\n"
            + result.stderr.strip()
        )
    entries = json.loads(result.stdout)
    if not isinstance(entries, list):
        raise RuntimeError("Expected a list of log entries")
    return entries


def check_smoke(entries):
    """Require INFO and ERROR events from the same synthetic verification run."""
    runs = {}
    for entry in entries:
        payload = entry.get("jsonPayload") or {}
        if payload.get("synthetic") is not True or not payload.get("verification_id"):
            continue
        runs.setdefault(payload["verification_id"], set()).add((payload.get("event"), entry.get("severity")))
    return sorted(
        run
        for run, events in runs.items()
        if {
            ("logging.smoke.started", "INFO"),
            ("logging.smoke.handled_error", "ERROR"),
        }.issubset(events)
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("filter", "read", "verify"))
    parser.add_argument("--project", default="atlas-513600")
    parser.add_argument("--location", default="us-east1")
    parser.add_argument("--cluster", default="atlas-dev-cluster")
    parser.add_argument("--namespace", default="atlas")
    parser.add_argument("--service", choices=sorted(SERVICES))
    parser.add_argument("--errors", action="store_true")
    parser.add_argument("--campaign-id")
    parser.add_argument("--verification-id")
    parser.add_argument("--freshness", default="1h")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument(
        "--output", type=Path, help="Save returned log JSON as evidence; existing files are not overwritten"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 1000:
        parser.error("--limit must be between 1 and 1000")
    if args.action == "verify" and (args.errors or args.campaign_id or args.service not in (None, "smoke")):
        parser.error("verify queries both synthetic INFO/ERROR events; use --verification-id to select a run")
    if args.action == "verify" and not args.verification_id:
        parser.error("verify requires --verification-id from the Job output")
    if args.output and args.output.exists():
        parser.error("--output already exists; choose a new evidence filename")
    service = "smoke" if args.action == "verify" else args.service
    query = build_filter(
        project=args.project,
        location=args.location,
        cluster=args.cluster,
        namespace=args.namespace,
        service=service,
        errors=args.errors,
        campaign_id=args.campaign_id,
        verification_id=args.verification_id,
    )
    if args.action == "filter":
        print(query)
        return 0
    entries = read_logs(query, project=args.project, freshness=args.freshness, limit=args.limit)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(entries, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    if args.action == "verify":
        runs = [run for run in check_smoke(entries) if run == args.verification_id]
        if not runs:
            print(
                "No complete INFO/ERROR verification pair found. "
                "Check Job status, log ingestion, time range and access.",
                file=sys.stderr,
            )
            return 1
        print("PASS: Cloud Logging contains INFO and ERROR events for " + ", ".join(runs))
        return 0
    if not entries:
        print(
            "No matching logs. Check the time range, project, namespace, service name and log collection settings.",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(entries, indent=2, ensure_ascii=False))
    counts = Counter(entry.get("severity", "DEFAULT") for entry in entries)
    print(f"Returned {len(entries)} entries; severities: {dict(counts)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
