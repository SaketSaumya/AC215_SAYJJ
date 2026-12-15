"""Run Yuanke's five local capacity searches and request journeys through ATLAS.

Targets are isolated local containers from the accompanying targets.compose.yml.
Only this disposable local stack is used: no public demo sites, keys or model calls.
Results describe bounded short-run experiments, not production capacity guarantees.
"""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


SERVICES = [
    {"name": "podinfo", "repo": "https://github.com/stefanprodan/podinfo",
     "image": "stefanprodan/podinfo:6.7.1", "port": 9898},
    {"name": "ealen", "repo": "https://github.com/Ealenn/Echo-Server",
     "image": "ealen/echo-server:0.9.2", "port": 80},
    {"name": "mendhak", "repo": "https://github.com/mendhak/docker-http-https-echo",
     "image": "mendhak/http-https-echo:37", "port": 8080},
    {"name": "jmalloc", "repo": "https://github.com/jmalloc/echo-server",
     "image": "jmalloc/echo-server:latest", "port": 8080},
    {"name": "json-server", "repo": "https://github.com/clue/docker-json-server",
     "image": "clue/json-server:latest", "port": 80},
]


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def archive_artifacts(folder):
    """Retain original k6 points (gzip), logs and summaries beyond local cleanup."""
    experiments = json.loads((folder / "experiments.json").read_text())
    runtime = Path("runtime-artifacts").resolve()
    index = []
    for experiment in experiments:
        for run in experiment.get("runs", []):
            for kind, original in ((run.get("result") or {}).get("artifacts") or {}).items():
                source = Path(original)
                if not source.exists() and Path(str(source) + ".gz").exists():
                    source = Path(str(source) + ".gz")
                if not source.exists() or not source.resolve().is_relative_to(runtime):
                    continue
                destination = folder / "artifacts" / run["run_id"] / source.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                if kind == "raw_metrics" and source.suffix != ".gz":
                    destination = Path(str(destination) + ".gz")
                    with source.open("rb") as incoming, gzip.open(destination, "wb") as outgoing:
                        shutil.copyfileobj(incoming, outgoing)
                else:
                    shutil.copyfile(source, destination)
                index.append({"run_id": run["run_id"], "kind": kind,
                              "file": str(destination.relative_to(folder)),
                              "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
    save(folder / "artifact-index.json", index)


def call(base, method, path, body=None):
    request = Request(base + path, method=method,
                      data=json.dumps(body).encode() if body is not None else None,
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"{method} {path}: HTTP {exc.code}: {exc.read().decode()[:1000]}") from None


def step(name, method, path, *, body=None, checks=None, extract=None, status=200):
    result = {"name": name, "method": method, "path": path,
              "expect": {"status": status, "checks": checks or [], "max_latency_ms": 2000},
              "extract": extract or {}}
    if body is not None:
        result.update(body=body, headers={"Content-Type": "application/json"})
    return result


def equals(path, value):
    return {"path": path, "op": "equals", "value": value}


def journey(name):
    if name == "json-server":
        return [
            step("Create post", "POST", "/posts", body={"title": "ATLAS {{$id}}", "done": False},
                 extract={"post_id": "$.id"}, status=201),
            step("Read own post", "GET", "/posts/{{post_id}}", checks=[equals("$.done", False)]),
            step("Update own post", "PATCH", "/posts/{{post_id}}", body={"done": True},
                 checks=[equals("$.done", True)]),
            step("Delete own post", "DELETE", "/posts/{{post_id}}"),
            step("Confirm removed", "GET", "/posts/{{post_id}}", status=404),
        ]
    if name == "podinfo":
        return [step("Check health", "GET", "/healthz"),
                step("Read instance version", "GET", "/", checks=[equals("$.version", "6.7.1")]),
                step("Echo order", "POST", "/echo", body={"order": "{{$id}}", "item": "tea"}, status=202)]
    if name == "ealen":
        return [step("Submit order", "POST", "/orders", body={"order_id": "{{$id}}", "item": "tea"},
                     checks=[equals("$.request.body.item", "tea")],
                     extract={"order_id": "$.request.body.order_id"}),
                step("Read order request", "GET", "/orders/{{order_id}}", checks=[equals("$.http.method", "GET")]),
                step("Update order request", "PUT", "/orders/{{order_id}}", body={"state": "confirmed"},
                     checks=[equals("$.request.body.state", "confirmed")])]
    if name == "mendhak":
        return [step("Discover request endpoint", "GET", "/", checks=[equals("$.method", "GET")]),
                step("Submit order payload", "POST", "/orders/{{$id}}", body={"item": "tea"},
                     checks=[equals("$.method", "POST")], extract={"order_path": "$.path"}),
                step("Follow saved request path", "GET", "/orders/{{$id}}",
                     checks=[equals("$.method", "GET"), equals("$.path", "{{order_path}}")])]
    return [step("Open echo service", "GET", "/"),
            step("Submit request", "POST", "/orders/{{$id}}", body={"item": "tea"}),
            step("Follow up request", "GET", "/orders/{{$id}}")]


def campaign(base, service, kind, folder):
    target = {"type": "endpoint", "url": f"http://{service['name']}:{service['port']}", "health_path": "/"}
    capacity = kind == "capacity"
    spec = {
        "objective": {"type": "capacity_estimation" if capacity else "flow_verification"},
        "workload": {"method": "GET", "path": "/"},
        "slo": {"p95_latency_ms": 50, "max_error_rate": 0.01} if capacity else {},
        "constraints": {
            "budget": {"max_experiments": 16 if capacity else 1,
                       "max_total_runtime_sec": 240 if capacity else 60, "max_cost_usd": 1},
            "execution": {"max_rps": 1000, "max_concurrency": 100, "max_experiment_duration_sec": 60},
        },
    }
    if not capacity:
        steps = journey(service["name"])
        spec["workload"] = {"method": steps[0]["method"], "path": steps[0]["path"]}
        spec["flow"] = {"name": service["name"] + " request journey", "steps": steps,
                        "run": {"users": 2, "journeys_per_user": 5, "pass_threshold": 1,
                                "max_duration_sec": 60}}
    request = {"title": f"Yuanke evaluation: {service['name']} {kind}",
               "intent": f"Evaluate local {service['name']} {kind}; use the supplied explicit specification.",
               "spec": {"target": target, "specs": [spec], "total_budget_usd": 1}}
    save(folder / "request.json", request)
    detail = call(base, "POST", "/api/v1/campaigns", request)
    cid = detail["id"]
    save(folder / "created.json", detail)
    prefix = f"/api/v1/campaigns/{cid}"
    print(service["name"], kind, cid, flush=True)
    approved, stopped, last_round = False, False, -1
    deadline = time.monotonic() + 480
    while time.monotonic() < deadline:
        detail = call(base, "GET", prefix)
        if detail["phase"] == "AWAITING_APPROVAL" and not approved:
            call(base, "POST", prefix + "/approve", {"spec_version": detail["spec_version"]})
            approved = True
        if detail.get("iteration", 0) != last_round:
            last_round = detail.get("iteration", 0)
            print(" ", service["name"], kind, detail["phase"], "round", last_round, flush=True)
        if detail["status"] != "ACTIVE":
            break
        if detail["phase"] in ("NEEDS_INPUT", "REJECTED"):
            save(folder / "blocked.json", detail)
            call(base, "POST", prefix + "/stop", {"reason": "Evaluation input did not validate"})
        # Don't spend the whole budget repeating an uninformative shortfall.
        if capacity and last_round >= 3 and not stopped:
            experiments = call(base, "GET", prefix + "/experiments")
            evidence = [e["evidence"] for e in experiments if e.get("evidence")]
            recent = evidence[-3:]
            if len(recent) == 3 and all((x.get("quality") or {}).get("status") == "PARTIAL" for x in recent):
                call(base, "POST", prefix + "/stop",
                     {"reason": "Three PARTIAL samples; cannot establish a valid bound"})
                stopped = True
        time.sleep(1)
    else:
        call(base, "POST", prefix + "/stop", {"reason": "Evaluation wall-clock deadline"})
        raise TimeoutError(f"{service['name']} {kind} exceeded deadline; stop requested")
    save(folder / "campaign.json", detail)
    for suffix in ("report", "experiments", "events"):
        save(folder / (suffix + ".json"), call(base, "GET", prefix + "/" + suffix))
    archive_artifacts(folder)
    print("RESULT", service["name"], kind, detail["status"], detail.get("stop_reason"), flush=True)
    return cid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:3100")
    parser.add_argument("--output", type=Path, default=Path("docs/ms5/evaluation/yuanke-20261214"))
    parser.add_argument("--service", choices=[s["name"] for s in SERVICES])
    args = parser.parse_args()
    ready = call(args.base, "GET", "/readyz")
    if ready.get("stubbed_services") != []:
        raise RuntimeError("Refusing to evaluate stubbed services")
    save(args.output / "readiness.json", ready)
    images = json.loads(subprocess.check_output(["docker", "image", "inspect", *[s["image"] for s in SERVICES]]))
    save(args.output / "environment.json", {
        "checked_at": datetime.now(timezone.utc).isoformat(), "host": platform.platform(),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "target_limits": {"cpus": 0.5, "memory_mib": 128}, "max_rps": 1000,
        "measurement_seconds": 10, "warmup_seconds": 2, "capacity_p95_slo_ms": 50,
        "images": [{"tags": x["RepoTags"], "id": x["Id"], "digests": x["RepoDigests"],
                    "architecture": x["Architecture"], "size_bytes": x["Size"]} for x in images],
        "services": SERVICES,
    })
    for service in SERVICES:
        if args.service and args.service != service["name"]:
            continue
        for kind in ("journey", "capacity"):
            folder = args.output / service["name"] / kind
            if (folder / "report.json").exists():
                print("SKIP saved result", folder, flush=True)
                continue
            try:
                campaign(args.base, service, kind, folder)
            except Exception as exc:
                save(folder / "error.json", {"type": type(exc).__name__, "message": str(exc)})
                print("ERROR", service["name"], kind, exc, flush=True)


if __name__ == "__main__":
    main()
