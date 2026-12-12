"""Record a bounded frontend replica scale-up/down; default is read-only planning."""

import argparse
import json
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

DEPLOYMENT = "atlas-frontend"


class Demo:
    def __init__(self, context, output, timeout=300):
        self.prefix = ["kubectl", "--context", context, "-n", "atlas", "--request-timeout=20s"]
        self.output = output
        self.timeout = timeout

    def command(self, *args):
        command = [*self.prefix, *args]
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.record("command", command=command, returncode=result.returncode)
        if result.returncode:
            raise RuntimeError(f"kubectl {args[0]} failed (exit {result.returncode}); inspect cluster access/state")
        return result.stdout

    def record(self, event, **fields):
        row = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
        with (self.output / "scaling.jsonl").open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)

    def deployment(self):
        return json.loads(self.command("get", "deployment", DEPLOYMENT, "-o", "json"))

    def snapshot(self, stage, deployment):
        status = deployment.get("status", {})
        self.record(stage, uid=deployment["metadata"]["uid"],
                    generation=deployment["metadata"]["generation"],
                    observed_generation=status.get("observedGeneration", 0),
                    desired=deployment["spec"]["replicas"],
                    replicas=status.get("replicas", 0), ready=status.get("readyReplicas", 0),
                    available=status.get("availableReplicas", 0), updated=status.get("updatedReplicas", 0))

    @staticmethod
    def ready(deployment, replicas):
        status = deployment.get("status", {})
        return (deployment["spec"]["replicas"] == replicas
                and status.get("observedGeneration", 0) >= deployment["metadata"]["generation"]
                and all(status.get(key, 0) == replicas for key in
                        ("replicas", "updatedReplicas", "readyReplicas", "availableReplicas")))

    def wait(self, stage, replicas, uid):
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            deployment = self.deployment()
            if deployment["metadata"]["uid"] != uid or deployment["spec"]["replicas"] != replicas:
                raise RuntimeError("Deployment replaced or replica count changed concurrently; stop and inspect")
            self.snapshot(stage, deployment)
            if self.ready(deployment, replicas):
                return
            time.sleep(3)
        raise TimeoutError(f"{stage} did not become ready within {self.timeout}s")

    def scale(self, current, target, version):
        self.command("scale", f"deployment/{DEPLOYMENT}", f"--current-replicas={current}",
                     f"--replicas={target}", f"--resource-version={version}")

    def run(self, apply=False):
        hpas = json.loads(self.command("get", "hpa", "-o", "json"))
        if any(item["spec"]["scaleTargetRef"]["name"] == DEPLOYMENT for item in hpas["items"]):
            raise RuntimeError("Frontend has an HPA; coordinate with its owner instead of overriding autoscaling")
        before = self.deployment()
        original = before["spec"]["replicas"]
        uid = before["metadata"]["uid"]
        if not 1 <= original <= 3 or not self.ready(before, original):
            raise RuntimeError("Require a settled frontend with 1–3 replicas before demonstrating scaling")
        self.snapshot("before", before)
        self.record("plan", deployment=DEPLOYMENT, original=original, target=original + 1, apply=apply)
        if not apply:
            return
        # Save the recovery target before the first mutation, including ambiguous command failures.
        (self.output / "recovery.json").write_text(json.dumps({
            "context": self.prefix[2], "namespace": "atlas", "deployment": DEPLOYMENT,
            "uid": uid, "original_replicas": original, "temporary_replicas": original + 1,
        }, indent=2) + "\n")
        try:
            self.scale(original, original + 1, before["metadata"]["resourceVersion"])
            self.wait("scaled_up", original + 1, uid)
        finally:
            try:
                current = self.deployment()
                if current["metadata"]["uid"] != uid:
                    raise RuntimeError("Deployment was replaced; refusing to change a different deployment")
                replicas = current["spec"]["replicas"]
                if replicas == original + 1:
                    self.scale(replicas, original, current["metadata"]["resourceVersion"])
                elif replicas != original:
                    raise RuntimeError("Replica count changed externally; manual recovery required")
                self.wait("restored", original, uid)
            except BaseException:
                self.record("restore_failed", recovery_file="recovery.json")
                raise
        self.record("success")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True, help="Explicit kubectl context; never uses the implicit default")
    parser.add_argument("--output", type=Path, required=True, help="New evidence directory")
    parser.add_argument("--apply", action="store_true", help="Scale up by one, then restore the original replicas")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)

    def interrupted(signum, frame):
        raise KeyboardInterrupt(f"signal {signum}")

    signal.signal(signal.SIGTERM, interrupted)
    demo = Demo(args.context, args.output)
    try:
        demo.run(args.apply)
    except BaseException as exc:
        demo.record("failed", error=type(exc).__name__)
        raise


if __name__ == "__main__":
    main()
